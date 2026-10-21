"""Immutable cluster dossiers with independently reconciled original-cell evidence."""
from pathlib import Path
from tempfile import TemporaryDirectory
import duckdb
import pyarrow.parquet as pq
from fraud_scout.contracts.identity import canonical_id
from fraud_scout.investigations.io import config,require_inputs,load_json,store_json,store,artifacts,parquet_sql,literal,engine,copy_table,digest
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.storage.artifacts import verify_artifact
from fraud_scout.storage.mounts import artifact_path
from fraud_scout.ingestion.contracts import open_raw


def scoped_rows(bundle,source):
    members=','.join(literal(n) for n in bundle['graph']['nodes']) or "''"
    month=bundle['assessment']['scope']['service_month'];codes=','.join(literal(c) for c in sorted({e['hcpcs'] for e in bundle['graph']['directed_edges']})) or "''"
    return f'''SELECT * FROM {source} WHERE qualification_reason='selected' AND hcpcs IN ({codes})
        AND (billing_npi IN ({members}) OR servicing_npi IN ({members}))
        AND try_strptime(service_month,'%Y-%m') BETWEEN try_strptime({literal(month)},'%Y-%m')-INTERVAL 20 MONTH AND try_strptime({literal(month)},'%Y-%m')'''


def scoped_features(bundle,source):
    members=','.join(literal(n) for n in bundle['graph']['nodes']) or "''"
    return f"SELECT * FROM {source} WHERE billing_npi IN ({members}) AND family={literal(bundle['assessment']['scope']['family'])} AND service_month={literal(bundle['assessment']['scope']['service_month'])}"


def verify_cluster_bundle(bundle):
    try:
        if bundle['bundle_id']!=canonical_id('cluster_bundle',{k:v for k,v in bundle.items() if k!='bundle_id'}):return False
        required=[dict(dataset='hcpcs',program='Medicaid',provider_role=role,cohort='tryharder') for role in ('billing','servicing')]
        if bundle['required_scopes']!=required:return False
        if any(not verify_artifact(a) for a in artifacts(bundle)):return False
        lineage=load_json(bundle['lineage']);p=lineage['protocol'];require_inputs(p,*lineage['inputs'])
        by_stage={m['stage']:m for m in lineage['inputs']}
        if bundle['assessment'] not in [load_json(a) for a in by_stage['assessments']['payload']['clusters']]:return False
        if bundle['graph'] not in [load_json(a) for a in by_stage['communities']['payload']['graphs']]:return False
        with duckdb.connect(config={'threads':2,'memory_limit':'512MB','autoinstall_known_extensions':False,'autoload_known_extensions':False}) as db:
            typed=parquet_sql(by_stage['qualified']['payload']['typed_partitions']);rowmap=parquet_sql([bundle['row_map']])
            features=parquet_sql(by_stage['features']['payload']['feature_partitions']);frozen=parquet_sql([bundle['features']])
            for expected,actual in ((scoped_rows(bundle,typed),f'SELECT * FROM {rowmap}'),(scoped_features(bundle,features),f'SELECT * FROM {frozen}')):
                if db.execute(f'SELECT EXISTS((({expected}) EXCEPT ALL ({actual})) UNION ALL (({actual}) EXCEPT ALL ({expected})))').fetchone()[0]:return False
            raw=bundle['sources'][0];path=artifact_path(raw)
            columns=['BILLING_PROVIDER_NPI_NUM','SERVICING_PROVIDER_NPI_NUM','HCPCS_CODE','CLAIM_FROM_MONTH','TOTAL_PATIENTS','TOTAL_CLAIM_LINES','TOTAL_PAID']
            mismatch=' OR '.join(f'r.{c} IS DISTINCT FROM m.{c}' for c in columns)
            if db.execute(f'''SELECT count(*) FROM {rowmap} m LEFT JOIN read_parquet({literal(path)},file_row_number=true) r ON m.physical_ordinal=r.file_row_number
                WHERE r.file_row_number IS NULL OR {mismatch}''').fetchone()[0]:return False
            groups=pq.ParquetFile(path).metadata;offsets=[];offset=0
            for i in range(groups.num_row_groups):offsets.append((i,offset,groups.row_group(i).num_rows));offset+=groups.row_group(i).num_rows
            import pyarrow as pa
            db.register('publisher_offsets',pa.table(dict(row_group=[r[0] for r in offsets],start=[r[1] for r in offsets],size=[r[2] for r in offsets])))
            if db.execute(f'SELECT count(*) FROM {rowmap} m LEFT JOIN publisher_offsets o USING(row_group) WHERE o.start IS NULL OR row_in_group<0 OR row_in_group>=o.size OR physical_ordinal!=o.start+row_in_group').fetchone()[0]:return False
            # Reconcile monthly line and beneficiary-ratio facts from original cells.
            if db.execute(f'''WITH totals AS(SELECT billing_npi,hcpcs,service_month,sum(released_lines) AS lines,
                median(released_lines::DOUBLE/beneficiaries) AS ratio,count(*) AS cells FROM {rowmap} GROUP BY 1,2,3)
                SELECT count(*) FROM {frozen} f LEFT JOIN totals t USING(billing_npi,hcpcs,service_month)
                WHERE t.lines IS NULL OR f.released_lines!=t.lines OR f.original_cells!=t.cells OR abs(f.cell_lines_per_beneficiary-t.ratio)>1e-10''').fetchone()[0]:return False
            nodes=','.join(literal(n) for n in bundle['graph']['nodes']) or "''"
            expected=db.execute(f'''SELECT * FROM {parquet_sql(by_stage['features']['payload']['edge_partitions'])}
                WHERE source_npi IN ({nodes}) AND target_npi IN ({nodes}) AND family=? AND service_month=? ORDER BY source_npi,target_npi,hcpcs,service_month''',
                [bundle['assessment']['scope']['family'],bundle['assessment']['scope']['service_month']]).to_arrow_table().to_pylist()
            if expected!=bundle['graph']['directed_edges']:return False
        return True
    except (ValueError,KeyError,OSError,TypeError,duckdb.Error):return False


def package_clusters(assessments,evaluation,inputs,protocol,settings):
    cfg=config(protocol);require_inputs(protocol,assessments,evaluation,*inputs)
    stages={m['stage']:m for m in inputs}
    if not {'qualified','features','communities','references','scores','similarity'}<=stages.keys():raise ValueError('Incomplete evidence lineage')
    lineage=store_json(dict(protocol=protocol,inputs=inputs+[assessments,evaluation]),settings)
    source=next(s for s in cfg['sources'] if s['key']=='hcpcs')
    with open_raw(Path(settings['raw_root']),source['filename']) as (_,path):
        if digest(path)!=source['sha256']:raise ValueError('Original source integrity differs')
        raw=store(path,settings['artifact_root'])
    dependencies=artifacts(inputs+[assessments,evaluation])+[raw,lineage]
    graphs={load_json(a)['graph_id']:load_json(a) for a in stages['communities']['payload']['graphs']};bundles=[]
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        work=Path(folder)
        with engine(settings,work) as db:
            for index,artifact in enumerate(assessments['payload']['clusters']):
                assessment=load_json(artifact);graph=graphs[assessment['graph_id']]
                bundle=dict(assessment=assessment,graph=graph,lineage=lineage,dependencies=dependencies,sources=[raw],
                            model_promotion=[load_json(a) for a in evaluation['payload']['promotion']],
                            scope=dict(dataset='hcpcs',program='Medicaid',provider_role='billing',cohort='tryharder'),
                            required_scopes=[dict(dataset='hcpcs',program='Medicaid',provider_role=role,cohort='tryharder') for role in ('billing','servicing')])
                rows=work/f'rows-{index}.parquet';features=work/f'features-{index}.parquet'
                copy_table(db,scoped_rows(bundle,parquet_sql(stages['qualified']['payload']['typed_partitions']))+' ORDER BY physical_ordinal',rows)
                copy_table(db,scoped_features(bundle,parquet_sql(stages['features']['payload']['feature_partitions'])),features)
                bundle.update(row_map=store(rows,settings['artifact_root']),features=store(features,settings['artifact_root']),
                    similarity=[load_json(a) for a in stages['similarity']['payload']['memberships'] if load_json(a)['scope']==assessment['scope']])
                bundle['bundle_id']=canonical_id('cluster_bundle',bundle)
                if not verify_cluster_bundle(bundle):raise ValueError('Cluster source reconciliation failed')
                bundles.append(store_json(bundle,settings))
    return make_manifest('packages',protocol,dict(bundles=bundles,retention_dependencies=[lineage]),inputs=[assessments['manifest_id'],evaluation['manifest_id']]+[m['manifest_id'] for m in inputs],
                         artifacts=dependencies+bundles)


def verify_pinned_cluster(bundle):
    """Bounded request checks after trusted catalog publication's full reconciliation.

    Full-population dependency hashing/reconstruction belongs to publication and
    scheduled audit, not an interactive read. Large scoped evidence gets descriptor
    metadata checks; small scoped files additionally get content hashes.
    """
    import stat
    try:
        if bundle['bundle_id']!=canonical_id('cluster_bundle',{k:v for k,v in bundle.items() if k!='bundle_id'}):return False
        for artifact in [bundle['row_map'],bundle['features']]+bundle['sources']:
            path=artifact_path(artifact);metadata=path.lstat()
            if path.resolve()!=path or not stat.S_ISREG(metadata.st_mode) or metadata.st_size!=artifact['bytes']:return False
        for artifact in (bundle['row_map'],bundle['features']):
            if artifact['bytes']<=8*1024**2 and not verify_artifact(artifact):return False
        return True
    except (ValueError,OSError,KeyError,TypeError):return False
