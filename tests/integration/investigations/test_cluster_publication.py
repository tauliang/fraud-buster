from copy import deepcopy
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from investigation_fixture import build_investigation_chain
from fraud_scout.contracts.identity import canonical_id
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.evidence import package_clusters, verify_cluster_bundle, verify_pinned_cluster
from fraud_scout.investigations.publication import publish_clusters
from fraud_scout.investigations.io import load_json, store, store_json
from fraud_scout.storage.mounts import artifact_path
from fraud_scout.contracts.errors import StaleVersion


def package(chain):
    e,inputs,a,v=chain
    return package_clusters(a,v,inputs,e['protocol'],e['settings'])


def rehash_bundle(bundle):
    return bundle | {'bundle_id': canonical_id('cluster_bundle', {k: v for k, v in bundle.items() if k != 'bundle_id'})}


def replace_lineage_stage(bundle, env, stage, payload_updates, artifacts):
    lineage = load_json(bundle['lineage'])
    inputs = []
    for manifest in lineage['inputs']:
        if manifest['stage'] == stage:
            manifest = make_manifest(stage, env['protocol'], manifest['payload'] | payload_updates, manifest['coverage'],
                                     inputs=manifest['input_ids'], artifacts=artifacts)
        inputs.append(manifest)
    return store_json(lineage | {'inputs': inputs}, env['settings'])


def test_edge_free_community_reconciles_publisher_cells(investigation_env):
    e = investigation_env
    seed = '1234567893'
    data = [row | {'SERVICING_PROVIDER_NPI_NUM': None} if row['BILLING_PROVIDER_NPI_NUM'] == seed else row
            for row in e['rows']]
    # Selected activity outside the exact code, month, and role scope stays out.
    data.extend([data[0] | {'HCPCS_CODE': 'A0002'}, data[0] | {'CLAIM_FROM_MONTH': '2018-10'}])
    e['protocol'] = e['prepare'](data=data)
    packages = package(build_investigation_chain(e))
    [bundle] = [item for artifact in packages['payload']['bundles'] if
                (item := load_json(artifact))['assessment']['scope']['service_month'] == '2018-09']

    assert bundle['assessment']['members'] == [seed]
    assert bundle['assessment']['status'] == 'provisional'
    assert bundle['graph']['directed_edges'] == []
    assert bundle['source_hcpcs'] == ['A0001']
    assert verify_cluster_bundle(bundle)
    features = pq.read_table(artifact_path(bundle['features'])).to_pylist()
    assert [(row['billing_npi'], row['hcpcs'], row['service_month'], row['released_lines']) for row in features] == [
        (seed, 'A0001', '2018-09', 120),
    ]
    row_map = pq.read_table(artifact_path(bundle['row_map'])).to_pylist()
    assert [(row['physical_ordinal'], row['row_group'], row['row_in_group']) for row in row_map] == [
        (i, i // 7, i % 7) for i in range(9)
    ]


@pytest.mark.parametrize('source_hcpcs', ([], ['A0001', 'Z9999'], ['A0001', 'A0001']))
def test_rehashed_source_code_scope_must_match_frozen_observations(investigation_chain, source_hcpcs):
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    assert not verify_cluster_bundle(rehash_bundle(bundle | {'source_hcpcs': source_hcpcs}))


def test_legacy_bundle_preserves_its_original_source_scope(investigation_chain):
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    del bundle['source_hcpcs']
    legacy = rehash_bundle(bundle)
    assert verify_cluster_bundle(legacy)
    assert verify_pinned_cluster(legacy)


def test_rehashed_assessment_members_must_match_frozen_community(investigation_chain):
    e, _, _, _ = investigation_chain
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    assessment = bundle['assessment'] | {'members': ['1234567893']}
    artifact = store_json(assessment, e['settings'])
    new_lineage = replace_lineage_stage(bundle, e, 'assessments', {'clusters': [artifact]}, [artifact])
    forged = rehash_bundle(bundle | {'assessment': assessment, 'lineage': new_lineage})

    assert not verify_cluster_bundle(forged)


def test_rehashed_raw_source_must_match_protocol_even_if_scoped_cells_match(investigation_chain, tmp_path):
    e, _, _, _ = investigation_chain
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    original = pq.read_table(artifact_path(bundle['sources'][0]))
    changed_path = tmp_path / 'alternate-publisher.parquet'
    pq.write_table(pa.concat_tables([original, original.slice(0, 1)]), changed_path, row_group_size=7)
    alternate = store(changed_path, e['settings']['artifact_root'])

    assert not verify_cluster_bundle(rehash_bundle(bundle | {'sources': [alternate]}))


@pytest.mark.parametrize('change', ({'TOTAL_CLAIM_LINES': 99999}, {'row_group': 99}, {'released_lines': 99999}))
def test_rehashed_row_map_is_checked_against_publisher_and_frozen_feature_facts(investigation_chain, tmp_path, change):
    e, inputs, _, _ = investigation_chain
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    rows = pq.read_table(artifact_path(bundle['row_map'])).to_pylist()
    month = bundle['assessment']['scope']['service_month']
    target = next(row['physical_ordinal'] for row in rows
                  if row['billing_npi'] == '1234567893' and row['service_month'] == month)

    def rewrite_cell(artifact):
        table = pq.read_table(artifact_path(artifact))
        records = table.to_pylist()
        for row in records:
            if row['physical_ordinal'] == target:
                row.update(change)
                path = tmp_path / 'altered-cell.parquet'
                pq.write_table(pa.Table.from_pylist(records, schema=table.schema), path)
                return store(path, e['settings']['artifact_root'])
        return artifact

    qualified = next(manifest for manifest in inputs if manifest['stage'] == 'qualified')
    typed = [rewrite_cell(artifact) for artifact in qualified['payload']['typed_partitions']]
    assert typed != qualified['payload']['typed_partitions']
    lineage = replace_lineage_stage(bundle, e, 'qualified', dict(typed_partitions=typed, row_sets=typed), typed)
    forged = rehash_bundle(bundle | {'row_map': rewrite_cell(bundle['row_map']), 'lineage': lineage})

    assert not verify_cluster_bundle(forged)


def test_publication_is_atomic_and_idempotent(db,investigation_chain,monkeypatch):
    import fraud_scout.investigations.publication as pub
    packages=package(investigation_chain)
    assert packages['state']=='complete',packages
    first=publish_clusters(db,packages,'test',0)
    assert first['state']=='complete'
    assert publish_clusters(db,packages,'test',0)==first
    assert db.execute('SELECT generation FROM investigation_channel').fetchone()[0]==1
    with pytest.raises(StaleVersion):publish_clusters(db,packages,'other',1)
    original=pub._register_artifact
    def broken(*args):raise ValueError('injected registration failure')
    monkeypatch.setattr(pub,'_register_artifact',broken)
    with pytest.raises(ValueError):publish_clusters(db,packages,'failed',0)
    assert db.execute("SELECT count(*) FROM investigation_channel WHERE channel='failed'").fetchone()[0]==0
    monkeypatch.setattr(pub,'_register_artifact',original)


def test_cluster_evidence_reproduces_members_edges_and_parent_locators(investigation_chain):
    e,inputs,a,v=investigation_chain;p=package(investigation_chain)
    assert p['state']=='complete'
    bundle=load_json(p['payload']['bundles'][0])
    assert bundle['assessment']['members']==['1234567893','1999999984']
    assert bundle['graph']['directed_edges']
    assert verify_cluster_bundle(bundle)
    assert bundle['row_map']['bytes']>0 and bundle['sources']
    forged=deepcopy(bundle);forged['graph']['directed_edges'][0]['released_lines']+=1
    assert not verify_cluster_bundle(forged)


def test_missing_reference_or_model_artifact_blocks_publication(db,investigation_chain):
    p=package(investigation_chain);bundle=load_json(p['payload']['bundles'][0]);source=bundle['dependencies'][0]
    artifact_path(source).chmod(0o600);artifact_path(source).write_bytes(b'corrupt')
    with pytest.raises(ValueError):publish_clusters(db,p,'test',0)
    assert db.execute('SELECT count(*) FROM investigation_channel').fetchone()[0]==0


def test_retention_records_all_dependencies(db,investigation_chain):
    p=package(investigation_chain);result=publish_clusters(db,p,'test',0)
    assert db.execute('SELECT count(*) FROM investigation_dependency').fetchone()[0]>10
    assert result['payload']['cluster_snapshot_ids']
    from fraud_scout.storage.retention import REFERENCES
    assert 'investigation_dependency' in REFERENCES and 'case_cluster_pin' in REFERENCES


def test_publication_rejects_invalid_stage_channel_and_unverified_bundle(db,investigation_chain,monkeypatch):
    import fraud_scout.investigations.publication as pub
    p=package(investigation_chain)
    with pytest.raises(ValueError,match='Complete packages'):publish_clusters(db,investigation_chain[0]['protocol'],'test',0)
    with pytest.raises(ValueError,match='Invalid channel'):publish_clusters(db,p,' bad',0)
    monkeypatch.setattr(pub,'verify_cluster_bundle',lambda b:False)
    with pytest.raises(ValueError,match='Unverified'):publish_clusters(db,p,'test',0)
    assert db.execute('SELECT count(*) FROM investigation_channel').fetchone()[0]==0


def test_rehashed_dossier_tampering_still_fails_source_reconciliation(investigation_chain,tmp_path):
    e,_,_,_=investigation_chain;b=load_json(package(investigation_chain)['payload']['bundles'][0])
    def table(artifact,change):
        source = pq.read_table(artifact_path(artifact))
        rows = source.to_pylist()
        rows[0].update(change)
        path = tmp_path / 'altered.parquet'
        pq.write_table(pa.Table.from_pylist(rows, schema=source.schema), path)
        return store(path,e['settings']['artifact_root'])
    # Recompute the outer digest: source validation must still catch the attack.
    for patch in (dict(required_scopes=[]),dict(assessment=b['assessment']|dict(status='credible_cluster')),
                  dict(graph=b['graph']|dict(nodes=[])),dict(row_map=b['row_map']|dict(sha256='0'*64)),
                  dict(row_map=table(b['row_map'],dict(released_lines=99999))),
                  dict(features=table(b['features'],dict(log_lines=99999.0)))):
        assert not verify_cluster_bundle(rehash_bundle(b|patch))
    # A graph matching a rewritten lineage must still reconcile actual role edges.
    graph=deepcopy(b['graph']);graph['directed_edges'][0]['released_lines']+=1
    artifact = store_json(graph, e['settings'])
    lineage = replace_lineage_stage(b, e, 'communities', {'graphs': [artifact]}, [artifact])
    fake = rehash_bundle(b | {'graph': graph, 'lineage': lineage})
    assert not verify_cluster_bundle(fake)
    assert not verify_pinned_cluster(rehash_bundle(b|dict(row_map=b['row_map']|dict(bytes=1))))
