from test_communities import graph_inputs
from fraud_scout.investigations.communities import discover_communities
from fraud_scout.investigations.assessment import assess_clusters
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.io import load_json


def test_assessment_wrapper_retains_member_specific_provisional_evidence(investigation_env):
    e=investigation_env;f,s,r=graph_inputs(e);c=discover_communities(f,s,r,e['protocol'],e['settings'])
    similarity=make_manifest('similarity',e['protocol'],dict(memberships=[]))
    result=assess_clusters(c,similarity,f,r,None,e['protocol'],e['settings'])
    assert result['state']=='complete'
    assert len(result['payload']['clusters'])==3
    assert all(load_json(a)['status']=='provisional' for a in result['payload']['clusters'])
    assert all(not any(r['corroborated'] for r in load_json(a)) for a in result['payload']['member_assessments'])
