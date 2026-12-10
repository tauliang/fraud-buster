from test_model_runner import synthetic_features
import pytest
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.model_runner import fit_score_population
from fraud_scout.investigations.similarity import cluster_similarity
from fraud_scout.investigations.io import load_json, store_json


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
    selection = store_json(dict(family='family', service_month='2021-01', seeds=[dict(observation_id='00000-2021-01')]), e['settings'])
    scores = make_manifest('scores', e['protocol'], scores['payload'] | {'selection': [selection]})
    unsupported = cluster_similarity(scores, features, e['protocol'], e['settings'])
    assert unsupported['state'] == 'complete'
    assert unsupported['payload']['memberships'] == []
    assert unsupported['reasons'] == ['similarity_training_transform_unavailable']


@pytest.mark.parametrize('has_transform', (True, False))
def test_empty_similarity_selection_retains_scope(investigation_env, has_transform):
    e = investigation_env
    protocol, settings = e['protocol'], e['settings']
    features = synthetic_features(e)
    trained = fit_score_population(features, protocol, settings)
    models = trained['payload']['model_artifacts'] if has_transform else []
    scope = {'family': 'family', 'service_month': '2022-01'}
    selection = store_json(scope | {'seeds': []}, settings)
    scores = make_manifest('scores', protocol, dict(model_artifacts=models, score_partitions=[], selection=[selection]))

    result = cluster_similarity(scores, features, protocol, settings)

    assert result['state'] == 'complete'
    assert result['reasons'] == []
    [artifact] = result['payload']['memberships']
    cohort = load_json(artifact)
    assert cohort['scope'] == scope
    assert cohort['memberships'] == []
    assert bool(cohort['model_hash']) is has_transform


def test_similarity_rejects_observation_ids_outside_the_declared_month(investigation_env):
    e = investigation_env
    protocol, settings = e['protocol'], e['settings']
    features = synthetic_features(e)
    trained = fit_score_population(features, protocol, settings)
    selection = store_json(dict(family='family', service_month='2022-01', seeds=[dict(observation_id='00000-2021-01')]), settings)
    scores = make_manifest('scores', protocol, trained['payload'] | {'selection': [selection]})

    with pytest.raises(ValueError, match='Similarity cohort coverage differs'):
        cluster_similarity(scores, features, protocol, settings)
