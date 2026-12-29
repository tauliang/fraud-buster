from test_communities import graph_inputs
from fraud_buster.investigations.communities import discover_communities
from fraud_buster.investigations.assessment import assess_clusters
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.io import load_json


def test_assessment_wrapper_retains_member_specific_provisional_evidence(investigation_env):
    e=investigation_env;f,s,r=graph_inputs(e);c=discover_communities(f,s,r,e['protocol'],e['settings'])
    similarity=make_manifest('similarity',e['protocol'],dict(memberships=[]))
    result=assess_clusters(c,similarity,f,r,None,e['protocol'],e['settings'])
    assert result['state']=='complete'
    assert len(result['payload']['clusters'])==3
    assert all(load_json(a)['status']=='provisional' for a in result['payload']['clusters'])
    assert all(not any(r['corroborated'] for r in load_json(a)) for a in result['payload']['member_assessments'])


def test_benchmark_outcomes_do_not_corrobate_novel_discovery(investigation_chain):
    from fraud_buster.investigations.contracts import make_manifest
    from fraud_buster.investigations.io import store_json,load_json
    from fraud_buster.investigations.assessment import assess_clusters
    e,stages,assessments,_=investigation_chain;q,refs,f,scores,similarity,communities=stages
    facts=[dict(npi='1234567893',eligible=True,case_key='heldout-outcome',split='test',known_at='2019-01-01',program='Medicaid',roles=['billing'],
        conduct_start='2018-01-01',conduct_end='2018-12-31',hcpcs_codes=['A0001'])]
    changed=make_manifest('references',e['protocol'],refs['payload']|dict(case_benchmark=[store_json(facts,e['settings'])]))
    actual=assess_clusters(communities,similarity,f,changed,None,e['protocol'],e['settings'])
    assert [load_json(a) for a in actual['payload']['clusters']]==[load_json(a) for a in assessments['payload']['clusters']]
