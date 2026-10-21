from test_model_runner import synthetic_features
from fraud_scout.investigations.model_runner import fit_score_population
from fraud_scout.investigations.evaluation import evaluate_campaign
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.io import load_json


def test_missing_reviews_keep_real_campaign_shadow_with_frozen_workload(investigation_env):
    e=investigation_env;p=e['protocol'];f=synthetic_features(e);s=fit_score_population(f,p,e['settings'])
    a=make_manifest('assessments',p,dict(clusters=[],member_assessments=[]));r=make_manifest('references',p,dict(identity_facts=[],interval_facts=[],case_benchmark=[],family_mapping=[]))
    result=evaluate_campaign(f,s,a,r,None,p,e['settings']);metrics=load_json(result['payload']['metrics'][0])
    assert metrics['status']=='shadow'
    assert len(metrics['selection']['top'])==20 and len(metrics['selection']['controls'])==10
    assert metrics['population_precision'] is None
    f=synthetic_features(e,providers=10);s=fit_score_population(f,p,e['settings'])
    result=evaluate_campaign(f,s,a,r,None,p,e['settings'])
    assert load_json(result['payload']['metrics'][0])['selection']['top']==[]
