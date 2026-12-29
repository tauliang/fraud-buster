from copy import deepcopy
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from investigation_fixture import build_investigation_chain
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.evidence import package_clusters, verify_cluster_bundle, verify_pinned_cluster
from fraud_buster.investigations.publication import publish_clusters
from fraud_buster.investigations.io import artifacts, load_json, store, store_json
from fraud_buster.storage.mounts import artifact_path
from fraud_buster.contracts.errors import StaleVersion


def package(chain):
    e,inputs,a,v=chain
    return package_clusters(a,v,inputs,e['protocol'],e['settings'])


def rehash_bundle(bundle):
    return bundle | {'bundle_id': canonical_id('cluster_bundle', {k: v for k, v in bundle.items() if k != 'bundle_id'})}


def with_lineage(bundle, lineage):
    dependencies = artifacts(load_json(lineage)['inputs']) + bundle['sources'] + [lineage]
    return bundle | {'lineage': lineage, 'dependencies': dependencies}


def replace_lineage_stage(bundle, env, stage, payload_updates, artifacts):
    return replace_lineage_stages(bundle, env, {stage: (payload_updates, artifacts)})


def replace_lineage_stages(bundle, env, changes):
    lineage = load_json(bundle['lineage'])
    inputs = []
    updated_ids = {}
    for manifest in lineage['inputs']:
        stage = manifest['stage']
        payload_updates, added = changes.get(stage, ({}, []))
        input_ids = [updated_ids.get(input_id, input_id) for input_id in manifest['input_ids']]
        replaced = artifacts({key: manifest['payload'][key] for key in payload_updates})
        kept = [item for item in manifest['artifacts'] if item not in replaced]
        value = make_manifest(stage, env['protocol'], manifest['payload'] | payload_updates, manifest['coverage'],
                              inputs=input_ids, artifacts=kept + added, reasons=manifest['reasons'])
        updated_ids[manifest['manifest_id']] = value['manifest_id']
        inputs.append(value)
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
    forged = rehash_bundle(with_lineage(bundle | {'assessment': assessment}, new_lineage))

    assert not verify_cluster_bundle(forged)


def test_rehashed_raw_source_must_match_protocol_even_if_scoped_cells_match(investigation_chain, tmp_path):
    e, _, _, _ = investigation_chain
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    original = pq.read_table(artifact_path(bundle['sources'][0]))
    changed_path = tmp_path / 'alternate-publisher.parquet'
    pq.write_table(pa.concat_tables([original, original.slice(0, 1)]), changed_path, row_group_size=7)
    alternate = store(changed_path, e['settings']['artifact_root'])

    assert not verify_cluster_bundle(rehash_bundle(bundle | {'sources': [alternate]}))


def test_rehashed_promotion_cannot_replace_frozen_evaluation(investigation_chain):
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    promotion = [bundle['model_promotion'][0] | {'status': 'pilot'}]
    assert not verify_cluster_bundle(rehash_bundle(bundle | {'model_promotion': promotion}))


def test_rehashed_similarity_cannot_replace_frozen_memberships(investigation_chain):
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    similarity = [dict(scope=bundle['assessment']['scope'], memberships=[{'observation_id': 'unrelated'}])]
    assert not verify_cluster_bundle(rehash_bundle(bundle | {'similarity': similarity}))


def test_rehashed_bundle_cannot_drop_dependencies_needed_for_retention(investigation_chain):
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    assert not verify_cluster_bundle(rehash_bundle(bundle | {'dependencies': bundle['dependencies'][1:]}))


@pytest.mark.parametrize('change', ('other_features', 'unknown_review', 'duplicate_stage', 'protocol_header',
                                    'stage_header', 'duplicate_predecessor'))
def test_rehashed_lineage_must_bind_exact_predecessors(investigation_chain, change):
    e, _, _, _ = investigation_chain
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    lineage = load_json(bundle['lineage'])
    [qualified] = [manifest for manifest in lineage['inputs'] if manifest['stage'] == 'qualified']
    if change == 'duplicate_stage':
        lineage['inputs'].insert(0, qualified)
    elif change == 'protocol_header':
        protocol = lineage['protocol'] | {'input_ids': ['f' * 64]}
        protocol['manifest_id'] = canonical_id('investigation_manifest', {k: v for k, v in protocol.items() if k != 'manifest_id'})
        lineage['protocol'] = protocol
    else:
        stage = 'evaluation' if change == 'unknown_review' else 'features'
        index = next(i for i, manifest in enumerate(lineage['inputs']) if manifest['stage'] == stage)
        manifest = lineage['inputs'][index]
        forged = deepcopy(manifest)
        if change == 'unknown_review':
            forged['input_ids'].append('f' * 64)
        elif change == 'stage_header':
            forged['transform_commit'] = 'f' * 40
        elif change == 'duplicate_predecessor':
            forged['input_ids'].append(qualified['manifest_id'])
        else:
            forged['input_ids'] = ['f' * 64, qualified['manifest_id']]
        forged['manifest_id'] = canonical_id('investigation_manifest', {k: v for k, v in forged.items() if k != 'manifest_id'})
        lineage['inputs'][index] = forged
    forged = store_json(lineage, e['settings'])
    assert not verify_cluster_bundle(rehash_bundle(with_lineage(bundle, forged)))


def test_verified_population_and_feature_adoption_is_valid_dossier_lineage(investigation_chain, monkeypatch):
    import subprocess
    from fraud_buster.investigations.lineage import require_predecessors
    from fraud_buster.investigations.protocol import adopt_features, adopt_population, freeze_protocol
    from fraud_buster.investigations.references import qualify_references

    e, inputs, _, _ = investigation_chain
    source = {item['stage']: item for item in inputs}
    old, settings = e['protocol'], e['settings']
    new = freeze_protocol(old['payload']['config'] | {'transform_commit': 'b' * 40}, settings)

    def unchanged_source(command, **kwargs):
        assert command[:2] == ['git', 'show']
        return Path(command[2].split(':', maxsplit=1)[1]).read_bytes()

    monkeypatch.setattr(subprocess, 'check_output', unchanged_source)
    current_qualified = adopt_population(source['qualified'], old, new, settings)
    current_references = qualify_references(new, settings)
    adopted = adopt_features(source['features'], source['qualified'], source['references'], old, new, settings,
                             current_qualified=current_qualified, current_references=current_references)
    parents = {'qualified': current_qualified, 'references': current_references}
    require_predecessors(current_qualified, parents, new)
    require_predecessors(adopted, parents, new)

    wrong_parent = make_manifest('features', new, adopted['payload'], adopted['coverage'],
                                 inputs=[*adopted['input_ids'], 'f' * 64], artifacts=adopted['artifacts'])
    with pytest.raises(ValueError, match='Lineage predecessor identity differs'):
        require_predecessors(wrong_parent, parents, new)


@pytest.mark.parametrize('field', ('weight', 'boundary', 'strength', 'seed', 'id', 'dropped_neighbor'))
def test_rehashed_graph_is_reconstructed_from_frozen_scores_and_edges(investigation_chain, field):
    e, _, _, _ = investigation_chain
    dropped = '1000000012'
    if field == 'dropped_neighbor':
        extra = e['rows'][8] | {'SERVICING_PROVIDER_NPI_NUM': dropped, 'TOTAL_CLAIM_LINES': 12}
        e['protocol'] = e['prepare'](data=[*e['rows'], extra])
        investigation_chain = build_investigation_chain(e)
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    graph = deepcopy(bundle['graph'])
    if field == 'weight':
        graph['analytical_edges'][0]['weight'] += 0.125
    elif field == 'boundary':
        graph['boundary'][graph['nodes'][0]]['external_neighbors'] += 1
    elif field == 'strength':
        graph['analytical_strengths'][graph['nodes'][0]] += 1
    elif field == 'seed':
        graph['seeds'] = graph['nodes']
    elif field == 'dropped_neighbor':
        graph['nodes'].remove(dropped)
        graph['boundary'].pop(dropped)
        graph['analytical_strengths'].pop(dropped)
        graph['analytical_edges'] = [edge for edge in graph['analytical_edges'] if dropped not in (edge['source'], edge['target'])]
        graph['directed_edges'] = [edge for edge in graph['directed_edges'] if dropped not in (edge['source_npi'], edge['target_npi'])]

    descriptor = {key: value for key, value in graph.items() if key != 'graph_id'}
    graph['graph_id'] = 'f' * 64 if field == 'id' else canonical_id('observed_graph', descriptor)
    old_assessment = bundle['assessment']
    scope = old_assessment['scope']
    kept_members = sorted(set(old_assessment['members']) & set(graph['nodes']))
    community_id = canonical_id('relationship_community', dict(graph_id=graph['graph_id'], members=kept_members,
                                                              config_hash=e['protocol']['config_hash']))
    assessment = old_assessment | {'graph_id': graph['graph_id'], 'community_id': community_id, 'members': kept_members}
    group = {key: assessment[key] for key in ('community_id', 'members', 'graph_id', 'scope')}
    graph_artifact = store_json(graph, e['settings'])
    members = store_json(dict(scope=scope, graph_id=graph['graph_id'], communities=[group]), e['settings'])
    assessment_artifact = store_json(assessment, e['settings'])
    lineage = replace_lineage_stages(bundle, e, {
        'communities': (dict(graphs=[graph_artifact], memberships=[members]), [graph_artifact, members]),
        'assessments': (dict(clusters=[assessment_artifact]), [assessment_artifact]),
    })

    assert not verify_cluster_bundle(rehash_bundle(with_lineage(bundle | {'graph': graph, 'assessment': assessment}, lineage)))


@pytest.mark.parametrize(('change', 'historical'), (({'TOTAL_CLAIM_LINES': 99999}, False), ({'row_group': 99}, False),
                         ({'released_lines': 99999}, False), ({'released_lines': 99999}, True), ({'source_row_id': 'f' * 64}, True)))
def test_rehashed_row_map_is_checked_against_publisher_and_frozen_feature_facts(investigation_chain, tmp_path, change, historical):
    e, inputs, _, _ = investigation_chain
    bundle = load_json(package(investigation_chain)['payload']['bundles'][0])
    rows = pq.read_table(artifact_path(bundle['row_map'])).to_pylist()
    month = '2018-01' if historical else bundle['assessment']['scope']['service_month']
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
    forged = rehash_bundle(with_lineage(bundle | {'row_map': rewrite_cell(bundle['row_map'])}, lineage))

    assert not verify_cluster_bundle(forged)


def test_publication_is_atomic_and_idempotent(db,investigation_chain,monkeypatch):
    import fraud_buster.investigations.publication as pub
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
    from fraud_buster.storage.retention import REFERENCES
    assert 'investigation_dependency' in REFERENCES and 'case_cluster_pin' in REFERENCES


def test_publication_rejects_invalid_stage_channel_and_unverified_bundle(db,investigation_chain,monkeypatch):
    import fraud_buster.investigations.publication as pub
    p=package(investigation_chain)
    with pytest.raises(ValueError,match='Complete packages'):publish_clusters(db,investigation_chain[0]['protocol'],'test',0)
    with pytest.raises(ValueError,match='Invalid channel'):publish_clusters(db,p,' bad',0)
    monkeypatch.setattr(pub,'verify_cluster_bundle',lambda b:False)
    with pytest.raises(ValueError,match='Unverified'):publish_clusters(db,p,'test',0)
    assert db.execute('SELECT count(*) FROM investigation_channel').fetchone()[0]==0


@pytest.mark.parametrize('change', ('other_bundle_lineage', 'other_package_input'))
def test_publication_binds_packages_and_bundles_to_the_same_lineage(db, investigation_chain, change):
    from fraud_buster.investigations.evaluation import evaluate_campaign

    e, inputs, assessments, _ = investigation_chain
    protocol, settings = e['protocol'], e['settings']
    original = package(investigation_chain)
    ids = original['input_ids']
    bundle_artifacts = original['payload']['bundles']
    if change == 'other_bundle_lineage':
        stages = {manifest['stage']: manifest for manifest in inputs}
        alternate = evaluate_campaign(stages['features'], stages['scores'], assessments, stages['references'],
                                      {'token': 'invalid'}, protocol, settings)
        other = package_clusters(assessments, alternate, inputs, protocol, settings)
        assert other['payload']['retention_dependencies'] != original['payload']['retention_dependencies']
        bundle_artifacts = other['payload']['bundles']
        assert verify_cluster_bundle(load_json(bundle_artifacts[0]))
    else:
        ids = [*ids, 'f' * 64]
    forged = make_manifest('packages', protocol, original['payload'] | {'bundles': bundle_artifacts},
                           original['coverage'], inputs=ids, artifacts=original['artifacts'])

    with pytest.raises(ValueError, match='lineage|Lineage'):
        publish_clusters(db, forged, 'verified-lineage', 0)
    assert db.execute("SELECT count(*) FROM investigation_channel WHERE channel='verified-lineage'").fetchone()[0] == 0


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
    fake = rehash_bundle(with_lineage(b | {'graph': graph}, lineage))
    assert not verify_cluster_bundle(fake)
    assert not verify_pinned_cluster(rehash_bundle(b|dict(row_map=b['row_map']|dict(bytes=1))))
