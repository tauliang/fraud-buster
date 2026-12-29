"""Immutable cluster dossiers with independently reconciled original-cell evidence."""
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.investigations.communities import observed_graph
from fraud_buster.investigations.io import config,load_json,store_json,store,artifacts,parquet_sql,literal,engine,copy_table,digest
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.lineage import require_lineage
from fraud_buster.investigations.selections import selection_cohorts
from fraud_buster.storage.artifacts import verify_artifact
from fraud_buster.storage.mounts import artifact_path
from fraud_buster.ingestion.contracts import open_raw


def scoped_rows(bundle,source):
    members=','.join(literal(n) for n in bundle['graph']['nodes']) or "''"
    month=bundle['assessment']['scope']['service_month']
    # Older bundles used the directed edge codes as their implicit source scope.
    source_hcpcs = bundle['source_hcpcs'] if 'source_hcpcs' in bundle else {edge['hcpcs'] for edge in bundle['graph']['directed_edges']}
    codes = ','.join(literal(code) for code in sorted(source_hcpcs)) or "''"
    return f'''SELECT * FROM {source} WHERE qualification_reason='selected' AND hcpcs IN ({codes})
        AND (billing_npi IN ({members}) OR servicing_npi IN ({members}))
        AND try_strptime(service_month,'%Y-%m') BETWEEN try_strptime({literal(month)},'%Y-%m')-INTERVAL 20 MONTH AND try_strptime({literal(month)},'%Y-%m')'''


def scoped_features(bundle,source):
    members=','.join(literal(n) for n in bundle['graph']['nodes']) or "''"
    return f"SELECT * FROM {source} WHERE billing_npi IN ({members}) AND family={literal(bundle['assessment']['scope']['family'])} AND service_month={literal(bundle['assessment']['scope']['service_month'])}"


def _source_hcpcs(db, feature_source, directed_edges):
    feature_codes = {code for (code,) in db.execute(f'SELECT DISTINCT hcpcs FROM {feature_source}').fetchall()}
    return sorted(feature_codes | {edge['hcpcs'] for edge in directed_edges})


def _different_rows(db, expected, actual):
    return db.execute(f'''SELECT EXISTS((({expected}) EXCEPT ALL ({actual}))
        UNION ALL (({actual}) EXCEPT ALL ({expected})))''').fetchone()[0]


def _scoped_similarity(manifest, scope):
    return [row for artifact in manifest['payload']['memberships'] if (row := load_json(artifact))['scope'] == scope]


def _publisher_rows_differ(db, rowmap, path, source_hash):
    columns = ('BILLING_PROVIDER_NPI_NUM', 'SERVICING_PROVIDER_NPI_NUM', 'HCPCS_CODE', 'CLAIM_FROM_MONTH',
               'TOTAL_PATIENTS', 'TOTAL_CLAIM_LINES', 'TOTAL_PAID')
    revision = canonical_id('dataset_revision', dict(dataset_id='medicaid-provider-spending', artifact_hash=source_hash))
    normalized = dict(billing_npi="nullif(trim(r.BILLING_PROVIDER_NPI_NUM),'')",
                      servicing_npi="nullif(trim(r.SERVICING_PROVIDER_NPI_NUM),'')",
                      hcpcs='trim(r.HCPCS_CODE)', service_month='r.CLAIM_FROM_MONTH',
                      released_lines='r.TOTAL_CLAIM_LINES', beneficiaries='r.TOTAL_PATIENTS',
                      source_revision_id=literal(revision))
    row_id_prefix = '{"contract_version":1,"kind":"source_row","payload":{"revision_id":"' + revision + '","row_group":'
    normalized['source_row_id'] = (f"sha256({literal(row_id_prefix)} || m.row_group::VARCHAR || "
                                   "',\"row_in_group\":' || m.row_in_group::VARCHAR || '}}')")
    normalized['grain_id'] = f'''sha256(to_json(struct_pack(revision:={literal(revision)},
        billing:={normalized['billing_npi']}, servicing:={normalized['servicing_npi']},
        code:={normalized['hcpcs']}, month:={normalized['service_month']})))'''
    expected = {column: f'r.{column}' for column in columns} | normalized
    mismatch = ' OR '.join(f'm.{column} IS DISTINCT FROM {expression}' for column, expression in expected.items())
    return db.execute(f'''SELECT EXISTS(SELECT 1 FROM {rowmap} m
        LEFT JOIN read_parquet({literal(path)}, file_row_number=true) r ON m.physical_ordinal=r.file_row_number
        WHERE r.file_row_number IS NULL OR {mismatch})''').fetchone()[0]


def verify_cluster_bundle(bundle):
    try:
        if bundle['bundle_id'] != canonical_id('cluster_bundle', {k: v for k, v in bundle.items() if k != 'bundle_id'}):
            return False
        required = [dict(dataset='hcpcs', program='Medicaid', provider_role=role, cohort='tryharder') for role in ('billing', 'servicing')]
        if bundle['required_scopes'] != required:
            return False
        if any(not verify_artifact(a) for a in artifacts(bundle)):
            return False
        lineage = load_json(bundle['lineage'])
        protocol = lineage['protocol']
        cfg = config(protocol)
        by_stage = require_lineage(protocol, lineage['inputs'])
        source = next(spec for spec in cfg['sources'] if spec['key'] == 'hcpcs')
        raw = bundle['sources']
        if [(item['sha256'], item['bytes']) for item in raw] != [(source['sha256'], source['bytes'])]:
            return False
        if bundle['dependencies'] != artifacts(lineage['inputs']) + raw + [bundle['lineage']]:
            return False

        assessment = bundle['assessment']
        graph = bundle['graph']
        scope = assessment['scope']
        if bundle['model_promotion'] != [load_json(a) for a in by_stage['evaluation']['payload']['promotion']]:
            return False
        if bundle['similarity'] != _scoped_similarity(by_stage['similarity'], scope):
            return False
        community = by_stage['communities']['payload']
        if assessment not in [load_json(a) for a in by_stage['assessments']['payload']['clusters']]:
            return False
        if graph not in [load_json(a) for a in community['graphs']]:
            return False
        expected_group = {key: assessment[key] for key in ('community_id', 'members', 'graph_id', 'scope')}
        if (expected_group['graph_id'], expected_group['scope']) != (graph['graph_id'], graph['scope']):
            return False
        if not any(expected_group in load_json(artifact)['communities'] for artifact in community['memberships']):
            return False
        with duckdb.connect(config={'threads':2,'memory_limit':'512MB','autoinstall_known_extensions':False,'autoload_known_extensions':False}) as db:
            [selection] = [row for row in selection_cohorts(by_stage['scores'])
                           if (row['family'], row['service_month']) == (scope['family'], scope['service_month'])]
            edge_source = parquet_sql(by_stage['features']['payload']['edge_partitions'])
            legacy = 'analytical_weight_method' not in graph and 'source_hcpcs' not in bundle
            expected_graph, _ = observed_graph(db, edge_source, by_stage['features']['manifest_id'], selection, cfg, legacy=legacy)
            if expected_graph != graph:
                return False

            typed = parquet_sql(by_stage['qualified']['payload']['typed_partitions'])
            rowmap = parquet_sql([bundle['row_map']])
            features = parquet_sql(by_stage['features']['payload']['feature_partitions'])
            frozen = parquet_sql([bundle['features']])
            if _different_rows(db, scoped_features(bundle, features), f'SELECT * FROM {frozen}'):
                return False

            if 'source_hcpcs' in bundle and bundle['source_hcpcs'] != _source_hcpcs(db, frozen, expected_graph['directed_edges']):
                return False
            if _different_rows(db, scoped_rows(bundle, typed), f'SELECT * FROM {rowmap}'):
                return False

            path = artifact_path(raw[0])
            if _publisher_rows_differ(db, rowmap, path, source['sha256']):
                return False

            groups = pq.ParquetFile(path).metadata
            offsets = []
            offset = 0
            for i in range(groups.num_row_groups):
                size = groups.row_group(i).num_rows
                offsets.append(dict(row_group=i, start=offset, size=size))
                offset += size
            db.register('publisher_offsets', pa.Table.from_pylist(offsets))
            if db.execute(f'''SELECT count(*) FROM {rowmap} m LEFT JOIN publisher_offsets o USING(row_group)
                WHERE o.start IS NULL OR row_in_group<0 OR row_in_group>=o.size
                OR physical_ordinal IS DISTINCT FROM o.start+row_in_group''').fetchone()[0]:
                return False
            # Reconcile monthly line and beneficiary-ratio facts from original cells.
            if db.execute(f'''WITH totals AS(SELECT billing_npi,hcpcs,service_month,sum(released_lines) AS lines,
                median(released_lines::DOUBLE/beneficiaries) AS ratio,count(*) AS cells FROM {rowmap} GROUP BY 1,2,3)
                SELECT count(*) FROM {frozen} f LEFT JOIN totals t USING(billing_npi,hcpcs,service_month)
                WHERE t.lines IS NULL OR f.released_lines!=t.lines OR f.original_cells!=t.cells OR abs(f.cell_lines_per_beneficiary-t.ratio)>1e-10''').fetchone()[0]:
                return False
        return True
    except (ValueError, KeyError, OSError, TypeError, StopIteration, duckdb.Error):
        return False


def package_clusters(assessments,evaluation,inputs,protocol,settings):
    cfg = config(protocol)
    retained = [*inputs, assessments, evaluation]
    stages = require_lineage(protocol, retained)
    lineage = store_json(dict(protocol=protocol, inputs=retained), settings)
    source=next(s for s in cfg['sources'] if s['key']=='hcpcs')
    with open_raw(Path(settings['raw_root']),source['filename']) as (_,path):
        if digest(path)!=source['sha256']:raise ValueError('Original source integrity differs')
        raw=store(path,settings['artifact_root'])
    dependencies = artifacts(retained) + [raw, lineage]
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
                copy_table(db,scoped_features(bundle,parquet_sql(stages['features']['payload']['feature_partitions'])),features)
                bundle['source_hcpcs'] = _source_hcpcs(db, f'read_parquet({literal(features)})', graph['directed_edges'])
                copy_table(db,scoped_rows(bundle,parquet_sql(stages['qualified']['payload']['typed_partitions']))+' ORDER BY physical_ordinal',rows)
                bundle.update(row_map=store(rows,settings['artifact_root']),features=store(features,settings['artifact_root']),
                    similarity=_scoped_similarity(stages['similarity'], assessment['scope']))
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
    try:
        if bundle['bundle_id']!=canonical_id('cluster_bundle',{k:v for k,v in bundle.items() if k!='bundle_id'}):
            return False
        for artifact in [bundle['row_map'],bundle['features']]+bundle['sources']:
            path = artifact_path(artifact)
            metadata = path.lstat()
            if path.resolve()!=path or not stat.S_ISREG(metadata.st_mode) or metadata.st_size!=artifact['bytes']:
                return False
        for artifact in (bundle['row_map'],bundle['features']):
            if artifact['bytes']<=8*1024**2 and not verify_artifact(artifact):
                return False
        return True
    except (ValueError, OSError, KeyError, TypeError):
        return False
