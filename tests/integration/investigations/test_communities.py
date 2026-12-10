from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.io import store,store_json,load_json
from fraud_scout.investigations.communities import discover_communities


def graph_inputs(e):
    edges=[]
    for month in ('2022-01','2022-02','2022-03'):
        for target in ('b','c','d','a'):
            edges.append(dict(source_npi='a',target_npi=target,source_role='billing',target_role='servicing',family='family',hcpcs='A',
                service_month=month,released_lines=100,original_cells=1,edge_type='observed_role_cooccurrence',source_global_degree=4,
                target_global_degree=1,source_global_strength=400,target_global_strength=100))
        edges.append(edges[-1]|{'source_npi':'d','target_npi':'outside'})
    path=Path(e['settings']['build_root'])/'edge-fixture.parquet';pq.write_table(pa.Table.from_pylist(edges),path);artifact=store(path,e['settings']['artifact_root'])
    f=make_manifest('features',e['protocol'],dict(feature_partitions=[],edge_partitions=[artifact],rule_candidates=[]))
    selections=[store_json(dict(family='family',service_month=m,seeds=[dict(billing_npi='b')]),e['settings']) for m in ('2022-01','2022-02','2022-03')]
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
    from fraud_scout.investigations.graph_stability import jaccard
    assert jaccard(['a','b','c'],['c','a','b'])==1
    assert jaccard(['a','b'],['b','c'])==1/3
    assert jaccard([],[])==0
