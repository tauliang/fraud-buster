from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.io import store,store_json,load_json
from fraud_buster.investigations.communities import discover_communities


def graph_inputs(e, seeds=('b',), reverse_lines=0):
    edges=[]
    for month in ('2022-01','2022-02','2022-03'):
        for target in ('b','c','d','a'):
            edges.append(dict(source_npi='a',target_npi=target,source_role='billing',target_role='servicing',family='family',hcpcs='A',
                service_month=month,released_lines=100,original_cells=1,edge_type='observed_role_cooccurrence',source_global_degree=4,
                target_global_degree=1,source_global_strength=400,target_global_strength=100))
        edges.append(edges[-1]|{'source_npi':'d','target_npi':'outside'})
        if reverse_lines:
            edges.append(edges[-1] | dict(source_npi='b', target_npi='a', released_lines=reverse_lines,
                                          source_global_strength=reverse_lines, target_global_strength=160))
    path=Path(e['settings']['build_root'])/'edge-fixture.parquet';pq.write_table(pa.Table.from_pylist(edges),path);artifact=store(path,e['settings']['artifact_root'])
    f=make_manifest('features',e['protocol'],dict(feature_partitions=[],edge_partitions=[artifact],rule_candidates=[]))
    selections=[store_json(dict(family='family',service_month=m,seeds=[dict(billing_npi=n) for n in seeds]),e['settings']) for m in ('2022-01','2022-02','2022-03')]
    s=make_manifest('scores',e['protocol'],dict(model_artifacts=[],score_partitions=[],selection=selections))
    r=make_manifest('references',e['protocol'],dict(identity_facts=[],interval_facts=[],case_benchmark=[],family_mapping=[]))
    return f,s,r


def test_hub_and_role_aliases_do_not_manufacture_fraud_members(investigation_env):
    e=investigation_env;result=discover_communities(*graph_inputs(e),e['protocol'],e['settings'])
    graphs=[load_json(a) for a in result['payload']['graphs']]
    assert len(graphs)==3
    assert graphs[0]['nodes']==['a','b']
    assert all(g['interpretation']=='observed_relationship_context_only' for g in graphs)


def test_requested_neighborhood_never_silently_truncates(investigation_env):
    e=investigation_env;e['protocol']=e['prepare'](max_graph_nodes=1)
    result=discover_communities(*graph_inputs(e),e['protocol'],e['settings'])
    assert result['state']=='blocked'
    assert 'blocked_graph_budget' in result['reasons']
    assert result['coverage']['metrics']['requested_nodes']==2


def test_actual_edges_and_external_degree_are_retained(investigation_env):
    e=investigation_env;result=discover_communities(*graph_inputs(e),e['protocol'],e['settings'])
    graph=load_json(result['payload']['graphs'][0])
    assert len(graph['directed_edges'])==2 # includes the original a->a self-loop
    assert graph['external_edges']==2
    assert graph['boundary']['a']['external_neighbors']==2
    assert graph['analytical_self_loops']==0
    stable=[load_json(a) for a in result['payload']['stability']]
    assert stable[-1]['communities'][0]['persistent_months']==3
    assert stable[-1]['communities'][0]['hub_removed_largest_component']==1


def test_stability_matches_members_not_arbitrary_cluster_labels():
    from fraud_buster.investigations.graph_stability import jaccard
    assert jaccard(['a','b','c'],['c','a','b'])==1
    assert jaccard(['a','b'],['b','c'])==1/3
    assert jaccard([],[])==0


def test_isolated_seed_retains_its_membership_and_zero_boundary(investigation_env):
    e = investigation_env
    result = discover_communities(*graph_inputs(e, ('b', 'isolated')), e['protocol'], e['settings'])
    graph = load_json(result['payload']['graphs'][0])
    assert graph['seeds'] == ['b', 'isolated']
    assert graph['nodes'] == ['a', 'b', 'isolated']
    assert graph['boundary']['isolated'] == {'external_neighbors': 0, 'global_neighbors': 0}
    assert [(edge['source_npi'], edge['target_npi']) for edge in graph['directed_edges']] == [('a', 'a'), ('a', 'b')]
    memberships = load_json(result['payload']['memberships'][0])['communities']
    assert [community['members'] for community in memberships] == [['a', 'b'], ['isolated']]


def test_isolated_seeds_count_toward_graph_budget(investigation_env):
    e = investigation_env
    e['protocol'] = e['prepare'](max_graph_nodes=1)
    result = discover_communities(*graph_inputs(e, ('isolated-a', 'isolated-b')), e['protocol'], e['settings'])
    assert result['state'] == 'blocked'
    assert result['coverage']['metrics'] == {'requested_nodes': 2, 'requested_edges': 0}


def test_empty_selection_keeps_an_empty_declared_neighborhood(investigation_env):
    e = investigation_env
    result = discover_communities(*graph_inputs(e, ()), e['protocol'], e['settings'])
    graph = load_json(result['payload']['graphs'][0])
    assert graph['scope'] == {'family': 'family', 'service_month': '2022-01'}
    assert graph['seeds'] == graph['nodes'] == graph['directed_edges'] == []
    assert load_json(result['payload']['memberships'][0])['communities'] == []


def test_bidirectional_weights_use_full_undirected_strength_excluding_self_loops(investigation_env):
    e = investigation_env
    result = discover_communities(*graph_inputs(e, reverse_lines=60), e['protocol'], e['settings'])
    graph = load_json(result['payload']['graphs'][0])

    # The a-b pair carries 160 lines. a's external links to c and d add 200 more.
    assert graph['analytical_edges'] == [{'source': 'a', 'target': 'b', 'weight': pytest.approx(2 / 3)}]
    assert graph['analytical_strengths'] == {'a': 360, 'b': 160}
    assert [(edge['source_npi'], edge['target_npi'], edge['released_lines']) for edge in graph['directed_edges']] == [
        ('a', 'a', 100), ('a', 'b', 100), ('b', 'a', 60),
    ]
    assert graph['external_edges'] == 2


def test_sensitivity_partitions_each_graph_once_per_parameter_pair(investigation_env, monkeypatch):
    import networkx as nx

    original = nx.community.louvain_communities
    calls = []

    def count_partition(graph, **kwargs):
        calls.append((kwargs['seed'], kwargs['resolution']))
        return original(graph, **kwargs)

    monkeypatch.setattr(nx.community, 'louvain_communities', count_partition)
    e = investigation_env
    seeds = ('b', *(f'isolated-{i}' for i in range(50)))
    result = discover_communities(*graph_inputs(e, seeds), e['protocol'], e['settings'])
    assert len(calls) <= 3 * 10
    for month_index, artifact in enumerate(result['payload']['stability']):
        rows = load_json(artifact)['communities']
        assert len(rows) == 51
        assert [row['parameter_stability'] for row in rows] == [0.5] + [1.0] * 50
        assert all(row['previous_jaccard'] == [1.0] * month_index for row in rows)
        assert [row['stable'] for row in rows] == [False] + [month_index == 2] * 50
        assert [row['hub_removed_largest_component'] for row in rows] == [1] + [0] * 50


def test_community_reads_all_and_only_matching_edges_with_the_full_union_schema(investigation_env, monkeypatch):
    from fraud_buster.investigations import communities
    from fraud_buster.investigations.io import config, engine, parquet_sql
    from fraud_buster.investigations.selections import selection_cohorts
    from fraud_buster.storage.mounts import artifact_path

    e = investigation_env
    f, s, r = graph_inputs(e)
    settings, protocol = e['settings'], e['protocol']
    rows = pq.read_table(artifact_path(f['payload']['edge_partitions'][0])).to_pylist()
    extras = [rows[0] | dict(family='unrelated', released_lines=0.5, provenance_only='unselected')]
    artifacts = []
    for index, values in enumerate([rows[::2], rows[1::2], extras]):
        path = Path(settings['build_root']) / f'scoped-edges-{index}.parquet'
        pq.write_table(pa.Table.from_pylist(values), path)
        artifacts.append(store(path, settings['artifact_root']))
    features = make_manifest('features', protocol, f['payload'] | {'edge_partitions':artifacts})
    graph = communities.observed_graph
    with engine(settings, Path(settings['build_root'])) as db:
        expected = [graph(db, parquet_sql(artifacts), features['manifest_id'], cohort, config(protocol))[0]
                    for cohort in selection_cohorts(s)]

    planned = []
    def trace(db, source, *args, **kwargs):
        planned.append(source)
        return graph(db, source, *args, **kwargs)
    monkeypatch.setattr(communities, 'observed_graph', trace)

    result = discover_communities(features, s, r, protocol, settings)
    actual = [load_json(a) for a in result['payload']['graphs']]
    assert actual == expected
    assert all(edge['provenance_only'] is None for g in actual for edge in g['directed_edges'])
    assert all(artifacts[0]['sha256'] in source and artifacts[1]['sha256'] in source
               and artifacts[2]['sha256'] not in source for source in planned)


@pytest.mark.parametrize('no_edge_partitions', (False, True))
def test_family_with_no_edge_rows_retains_its_declared_isolate(investigation_env, no_edge_partitions):
    e = investigation_env
    f, s, r = graph_inputs(e)
    settings, protocol = e['settings'], e['protocol']
    if no_edge_partitions:
        f = make_manifest('features', protocol, f['payload'] | {'edge_partitions':[]})
    selection = store_json(dict(family='no-edges',service_month='2022-01',seeds=[dict(billing_npi='verified-seed')]), settings)
    s = make_manifest('scores', protocol, s['payload'] | {'selection':[selection]})
    result = discover_communities(f, s, r, protocol, settings)

    [graph] = [load_json(a) for a in result['payload']['graphs']]
    assert graph['seeds'] == graph['nodes'] == ['verified-seed']
    assert graph['directed_edges'] == graph['analytical_edges'] == []
    assert graph['boundary'] == {'verified-seed': {'external_neighbors':0, 'global_neighbors':0}}
    assert graph['analytical_strengths'] == {'verified-seed':0}
