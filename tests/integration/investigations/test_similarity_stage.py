from test_model_runner import synthetic_features
from fraud_scout.investigations.model_runner import fit_score_population
from fraud_scout.investigations.similarity import cluster_similarity
from fraud_scout.investigations.io import load_json


def test_similarity_uses_frozen_models_and_exact_selected_scope(investigation_env):
    e=investigation_env;features=synthetic_features(e);scores=fit_score_population(features,e['protocol'],e['settings'])
    result=cluster_similarity(scores,features,e['protocol'],e['settings'])
    assert result['state']=='complete'
    cohorts=[load_json(a) for a in result['payload']['memberships']]
    assert sum(len(c['memberships']) for c in cohorts)==400
    assert all(c['model_hash'] for c in cohorts)


def test_similarity_wrapper_blocks_oversized_and_reports_missing_transform(investigation_env):
    e=investigation_env;e['protocol']=e['prepare'](max_similarity_rows=20)
    features=synthetic_features(e);scores=fit_score_population(features,e['protocol'],e['settings'])
    assert cluster_similarity(scores,features,e['protocol'],e['settings'])['state']=='blocked'
    features=synthetic_features(e,providers=10);scores=fit_score_population(features,e['protocol'],e['settings'])
    assert cluster_similarity(scores,features,e['protocol'],e['settings'])['payload']['memberships']==[]
