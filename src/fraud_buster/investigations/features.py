"""Out-of-core, original-grain-safe count windows and deterministic candidates."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import duckdb,pyarrow as pa
from fraud_buster.investigations.io import config,require_inputs,load_json,store_json,store,engine,parquet_sql,literal,copy_table
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.curation import _valid_npi
from fraud_buster.investigations.edges import edge_query
from fraud_buster.investigations.hypotheses import GROWTH


def _exclusion_table(references, as_of):
    facts = [
        dict(npi=r['npi'], role=role, start=r['start'], end=r.get('end'), fact_id=r['fact_id'])
        for artifact in references['payload']['interval_facts'] for r in load_json(artifact)
        if r.get('program') == 'Medicaid' and not r.get('waiver') and r['known_at'] <= as_of
        for role in r.get('roles', []) if role in ('billing', 'servicing')
    ]
    # A current snapshot can have no end dates at all. Keep the SQL types stable.
    schema = pa.schema([(key, pa.string()) for key in ('npi', 'role', 'start', 'end', 'fact_id')])
    return pa.Table.from_pylist(facts, schema=schema)


def _write_candidates(db, candidate_path):
    # Separate equality joins let DuckDB hash each role by NPI before testing dates.
    db.execute("""
        CREATE OR REPLACE VIEW exclusion_context AS
        WITH matched AS (
            SELECT s.billing_npi, s.hcpcs, s.service_month, e.*
            FROM source_cells s JOIN exclusions e ON e.npi = s.billing_npi
            WHERE e.role = 'billing'
            UNION ALL
            SELECT s.billing_npi, s.hcpcs, s.service_month, e.*
            FROM source_cells s JOIN exclusions e ON e.npi = s.servicing_npi
            WHERE e.role = 'servicing'
        )
        SELECT billing_npi, hcpcs, service_month, npi AS context_npi, role AS context_role,
               list_sort(list(DISTINCT fact_id)) AS reference_fact_ids
        FROM matched
        WHERE start <= service_month || '-01'
          AND ("end" IS NULL OR "end" > last_day(try_strptime(service_month, '%Y-%m'))::VARCHAR)
        GROUP BY 1,2,3,4,5
    """)
    copy_table(db, f"""
        SELECT *, 'persistent_growth' AS hypothesis FROM feature_rows WHERE {GROWTH}
        UNION ALL BY NAME
        SELECT f.*, 'dated_exclusion_activity_context' AS hypothesis,
               c.context_npi, c.context_role, c.reference_fact_ids,
               'activity_context_not_confirmed_payment_or_fraud' AS interpretation
        FROM feature_rows f JOIN exclusion_context c USING(billing_npi, hcpcs, service_month)
        ORDER BY observation_id, context_role, context_npi
    """, candidate_path)


def build_investigation_features(qualified,references,protocol,settings):
    cfg=config(protocol);started=time.monotonic();metrics={};completed=0;expected=0;bucket_index=None;count=0
    try:
        require_inputs(protocol,qualified,references)
        with TemporaryDirectory(prefix='investigation-features-',dir=settings['build_root']) as folder:
            work=Path(folder)
            mapping=[r for a in references['payload']['family_mapping'] for r in load_json(a)]
            output=dict(feature_partitions=[],edge_partitions=[],rule_candidates=[]);total=eligible=0
            with engine(settings,work,metrics) as db:
                db.execute('SET preserve_insertion_order=false')
                db.execute('SET partitioned_write_max_open_files=16')
                # Exact-code fallback is descriptive, never a claimed qualified clinical family.
                family_table=pa.Table.from_pylist(mapping) if mapping else pa.table({'code':pa.array([],type=pa.string()),'family':pa.array([],type=pa.string()),'start':pa.array([],type=pa.string()),'end':pa.array([],type=pa.string()),'known_at':pa.array([],type=pa.string())})
                db.register('families',family_table)
                db.register('exclusions', _exclusion_table(references, cfg['as_of']))
                source=parquet_sql(qualified['payload']['typed_partitions'])
                db.execute(f'''CREATE VIEW source_cells AS SELECT s.*,coalesce(f.family,'code:'||s.hcpcs) AS family
                    FROM {source} s LEFT JOIN families f ON s.hcpcs=f.code AND s.service_month>=f.start
                    AND (f."end" IS NULL OR s.service_month<f."end") AND f.known_at<={literal(cfg['as_of'])}
                    WHERE qualification_reason='selected' AND service_month BETWEEN {literal(cfg['start_month'])} AND {literal(cfg['end_month'])}''')
                count=db.execute('SELECT count(*) FROM source_cells').fetchone()[0]
                # A mapping overlap must not multiply the source cells.
                baseline=db.execute(f"SELECT count(*) FROM {source} WHERE qualification_reason='selected' AND service_month BETWEEN ? AND ?",[cfg['start_month'],cfg['end_month']]).fetchone()[0]
                if count!=baseline:
                    raise ValueError('Overlapping family mappings multiply source rows')
                # Partition by service family so complete provider histories and global family edges stay together.
                parts=work/'family-parts'
                db.execute(f"""COPY(SELECT billing_npi,servicing_npi,hcpcs,service_month,released_lines,beneficiaries,family,
                    cast('0x'||substr(sha256(family),1,2) AS INTEGER)%{cfg['buckets']} AS feature_bucket FROM source_cells)
                    TO {literal(parts)} (FORMAT PARQUET,PARTITION_BY(feature_bucket),COMPRESSION ZSTD)""")
                buckets=sorted(parts.glob('feature_bucket=*'));expected=len(buckets)
                if not buckets:
                    raise ValueError('No selected source cells')
                for index,bucket in enumerate(buckets):
                    bucket_index=index
                    db.execute(f"CREATE OR REPLACE VIEW source_cells AS SELECT * FROM read_parquet({literal(str(bucket/'*.parquet'))})")
                    # Qualification rejects duplicate biller/servicer/code/month
                    # grains, so each valid servicing ID has exactly one cell here.
                    # Preserve the v1 feature for frozen models and compare v2 in shadow.
                    db.execute(f'''CREATE OR REPLACE TEMP TABLE monthly AS SELECT billing_npi,hcpcs,family,service_month,
                        try_strptime(service_month,'%Y-%m')::DATE AS period,sum(released_lines)::BIGINT AS released_lines,
                        median(released_lines::DOUBLE/beneficiaries) AS cell_lines_per_beneficiary,
                        count(DISTINCT servicing_npi) FILTER(WHERE coalesce({_valid_npi('servicing_npi')},false))::BIGINT AS known_counterparties,
                        sum(CASE WHEN coalesce({_valid_npi('servicing_npi')},false) THEN released_lines ELSE 0 END)::DOUBLE/sum(released_lines) AS known_role_fraction,
                        max(released_lines)::DOUBLE/sum(released_lines) AS counterparty_concentration,
                        2 AS concentration_version,
                        max(released_lines)::DOUBLE/sum(released_lines) AS largest_cell_share,
                        (max(released_lines) FILTER (WHERE {_valid_npi('servicing_npi')}))::DOUBLE /
                            nullif(sum(released_lines) FILTER (WHERE {_valid_npi('servicing_npi')}),0)
                            AS known_provider_concentration,
                        count(*)::BIGINT AS original_cells FROM source_cells GROUP BY 1,2,3,4,5''')
                    # Finish the blocking windows before the year join and sorted
                    # export. A TEMP table retains exact list/integer types and spills.
                    db.execute('''CREATE OR REPLACE TEMP TABLE windowed AS SELECT *,
                        count(*) OVER base AS baseline_months,median(released_lines) OVER base AS baseline_median,
                        list_sort(list(released_lines) OVER base) AS baseline_counts,
                        count(*) OVER scoring AS scoring_months,min(released_lines) OVER scoring AS minimum_scoring_lines
                        FROM monthly WINDOW base AS(PARTITION BY billing_npi,hcpcs ORDER BY period RANGE BETWEEN INTERVAL 8 MONTH PRECEDING AND INTERVAL 3 MONTH PRECEDING),
                        scoring AS(PARTITION BY billing_npi,hcpcs ORDER BY period RANGE BETWEEN INTERVAL 2 MONTH PRECEDING AND CURRENT ROW)''')
                    db.execute(f'''CREATE OR REPLACE VIEW feature_rows AS SELECT sha256({literal(qualified['manifest_id'])}||w.billing_npi||w.hcpcs||w.service_month) AS observation_id,
                        w.* EXCLUDE(baseline_counts),
                        w.baseline_counts[3]::HUGEINT+w.baseline_counts[4]::HUGEINT AS baseline_twice,ln(1+w.released_lines) AS log_lines,
                        CASE WHEN w.baseline_median>0 THEN w.released_lines/w.baseline_median END AS baseline_ratio,
                        CASE WHEN w.baseline_median>0 THEN w.minimum_scoring_lines/w.baseline_median END AS minimum_ratio,
                        CASE WHEN previous.released_lines>0 THEN w.released_lines::DOUBLE/previous.released_lines END AS year_ratio,
                        CASE WHEN previous.released_lines IS NULL THEN 1.0 ELSE 0.0 END AS year_missing,
                        CASE WHEN w.baseline_months=6 AND w.scoring_months=3 AND w.baseline_median>0 THEN 'evaluable' ELSE 'not_evaluable_history' END AS eligibility,
                        CASE WHEN w.service_month>='2024-01' THEN 'preliminary_2024' ELSE 'primary_2018_2023' END AS period_status,
                        {literal(qualified['manifest_id'])} AS source_population_id,
                        strftime(w.period-INTERVAL 8 MONTH,'%Y-%m') AS window_start
                        FROM windowed w LEFT JOIN monthly previous ON w.billing_npi=previous.billing_npi AND w.hcpcs=previous.hcpcs AND previous.period=w.period-INTERVAL 12 MONTH''')
                    feature_path=work/f'features-{index}.parquet';edge_path=work/f'edges-{index}.parquet';candidate_path=work/f'candidates-{index}.parquet'
                    copy_table(db,'SELECT * FROM feature_rows ORDER BY family,service_month,billing_npi,hcpcs',feature_path)
                    copy_table(db,edge_query(),edge_path)
                    _write_candidates(db, candidate_path)
                    n,evaluable=db.execute("SELECT count(*),count(*) FILTER(WHERE eligibility='evaluable') FROM feature_rows").fetchone()
                    total+=n;eligible+=evaluable
                    for key,path in zip(output,(feature_path,edge_path,candidate_path)):output[key].append(store(path,settings['artifact_root']))
                    db.execute('DROP TABLE windowed')
                    db.execute('DROP TABLE monthly')
                    completed+=1
            lineage=store_json({'qualified':qualified,'references':references,'protocol':protocol},settings)
            coverage=dict(input_rows=qualified['coverage']['input_rows'],selected_rows=count,expected_partitions=expected,completed_partitions=completed,
                          eligible_observations=eligible,not_evaluable_observations=total-eligible,
                          scope='all_qualified_HCPCS_billing_code_month_observations',metrics=dict(elapsed_seconds=time.monotonic()-started,**metrics))
            return make_manifest('features',protocol,output,coverage,inputs=[qualified['manifest_id'],references['manifest_id']],
                                 reasons=references['reasons'],artifacts=[lineage]+[a for values in output.values() for a in values])
    except (ValueError,OSError,duckdb.Error) as exc:
        reason='feature_population_or_integrity_failure'
        if isinstance(exc,duckdb.OutOfMemoryException):reason='feature_memory_budget_exceeded'
        elif isinstance(exc,duckdb.InterruptException):reason='feature_execution_interrupted'
        elif 'memory budget exceeded' in str(exc).lower():reason='feature_process_memory_budget_exceeded'
        elif 'max_temp_directory_size' in str(exc):reason='feature_spill_budget_exceeded'
        diagnostic=dict(exception_type=type(exc).__name__,message=str(exc),bucket_index=bucket_index,
            expected_partitions=expected,completed_partitions=completed,reason=reason,metrics=metrics,
            elapsed_seconds=time.monotonic()-started)
        retained=[]
        try:retained=[store_json(diagnostic,settings)]
        except (ValueError,OSError):pass
        coverage=dict(input_rows=qualified['coverage']['input_rows'],selected_rows=count,expected_partitions=expected,
            completed_partitions=completed,failed_partitions=1,scope='incomplete_feature_population',
            metrics=dict(elapsed_seconds=time.monotonic()-started,**metrics))
        return make_manifest('features',protocol,None,coverage,state='failed',reasons=[reason],artifacts=retained)
