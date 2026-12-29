from test_model_runner import synthetic_features
import pytest
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.model_runner import fit_score_population
from fraud_buster.investigations.similarity import cluster_similarity
from fraud_buster.investigations.io import load_json, store_json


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


def test_similarity_scopes_all_family_partitions_and_reuses_only_current_model(investigation_env, monkeypatch):
    from contextlib import contextmanager
    from pathlib import Path

    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq

    from fraud_buster.investigations import similarity
    from fraud_buster.investigations.io import config, literal, parquet_sql, store
    from fraud_buster.investigations.selections import selection_cohorts
    from fraud_buster.storage.mounts import artifact_path

    e = investigation_env
    settings, protocol = e['settings'], e['protocol']
    base = synthetic_features(e)
    rows = pq.read_table(artifact_path(base['payload']['feature_partitions'][0])).to_pylist()
    target_parts = [[r for r in rows if int(r['observation_id'][:5]) % 2 == parity] for parity in range(2)]
    beta = [r | dict(family='other', observation_id='beta-'+r['observation_id'], log_lines=r['log_lines'] * 2)
            for r in rows]
    target_parts[0].append(beta.pop(0))
    future = [rows[0] | dict(family='unrelated', service_month='2024-05', observation_id='unrelated')]
    partitions = []
    for index, values in enumerate([*target_parts, beta, future]):
        path = Path(settings['build_root']) / f'scoped-similarity-{index}.parquet'
        pq.write_table(pa.Table.from_pylist(values), path)
        partitions.append(store(path, settings['artifact_root']))
    features = make_manifest('features', protocol, base['payload'] | {'feature_partitions': partitions})
    trained = fit_score_population(features, protocol, settings)
    scopes = [dict(family=family, service_month=month, seeds=[
        dict(observation_id=f'{prefix}{i:05}-{month}') for i in range(6)
    ]) for family,prefix in (('family',''),('other','beta-')) for month in ('2021-01','2022-01')]
    scores = make_manifest('scores', protocol, trained['payload'] | {
        'selection': [store_json(dict(cohorts=scopes), settings)],
    })

    model_loader, engine, similarity_rows = similarity.load_trusted_model, similarity.engine, similarity.similarity_rows
    cfg = config(protocol)
    models = {m['family']: m for a in scores['payload']['model_artifacts'] for m in load_json(a)['models']}
    expected, matrices = [], []
    with engine(settings, Path(settings['build_root'])) as db:
        db.execute(f'CREATE VIEW full_features AS SELECT * FROM {parquet_sql(partitions)}')
        for cohort in selection_cohorts(scores):
            scope = {k: cohort[k] for k in ('family','service_month')}
            ids = ','.join(literal(seed['observation_id']) for seed in cohort['seeds'])
            selected = db.execute(f'''SELECT * FROM full_features WHERE family=? AND service_month=?
                AND observation_id IN ({ids}) ORDER BY observation_id''', list(scope.values())).to_arrow_table().to_pylist()
            model = models[scope['family']]
            imputer, scaler, _ = model_loader(model, settings)
            values = scaler.transform(imputer.transform(similarity.matrix(selected)))
            matrices.append(values)
            expected.append(dict(scope=scope, memberships=similarity_rows(selected, values, scope, cfg),
                                 model_hash=model['artifact']['sha256'], parameters=dict(min_cluster_size=5,min_samples=5,method='eom')))

    planned, loaded, observed = [], [], []

    @contextmanager
    def trace_engine(*args, **kwargs):
        with engine(*args, **kwargs) as db:
            class Trace:
                def execute(self, query, *values):
                    if 'VIEW features AS' in query:
                        planned.append(query)
                    return db.execute(query, *values)
            yield Trace()

    def trace_model(model, runtime):
        loaded.append(model['family'])
        return model_loader(model, runtime)

    def trace_matrix(rows, values, scope, cfg):
        observed.append(values.copy())
        return similarity_rows(rows, values, scope, cfg)

    monkeypatch.setattr(similarity, 'engine', trace_engine)
    monkeypatch.setattr(similarity, 'load_trusted_model', trace_model)
    monkeypatch.setattr(similarity, 'similarity_rows', trace_matrix)
    result = cluster_similarity(scores, features, protocol, settings)

    assert [load_json(a) for a in result['payload']['memberships']] == expected
    for actual, baseline in zip(observed, matrices, strict=True):
        np.testing.assert_array_equal(actual, baseline)
    assert loaded == ['family','other']
    assert len(planned) == 2
    assert [{i for i,a in enumerate(partitions) if a['sha256'] in query} for query in planned] == [{0,1},{0,2}]

    other_family_seed = dict(family='family', service_month='2020-01',
                             seeds=[dict(observation_id='beta-00000-2020-01')])
    wrong_scope = make_manifest('scores', protocol, trained['payload'] | {
        'selection':[store_json(other_family_seed, settings)],
    })
    with pytest.raises(ValueError, match='Similarity cohort coverage differs'):
        cluster_similarity(wrong_scope, features, protocol, settings)


def test_similarity_refuses_seed_from_other_family_and_corrupt_transform(investigation_env):
    from fraud_buster.storage.mounts import artifact_path

    e = investigation_env
    protocol, settings = e['protocol'], e['settings']
    features = synthetic_features(e)
    trained = fit_score_population(features, protocol, settings)
    descriptor = load_json(trained['payload']['model_artifacts'][0])
    wrong_model = descriptor['models'][0] | {'family': 'absent'}
    models = store_json(descriptor | {'models': [wrong_model]}, settings)
    selection = store_json(dict(family='absent',service_month='2022-01',
                                seeds=[dict(observation_id='00000-2022-01')]), settings)
    scores = make_manifest('scores', protocol, trained['payload'] | {'model_artifacts':[models],'selection':[selection]})
    with pytest.raises(ValueError, match='Similarity cohort coverage differs'):
        cluster_similarity(scores, features, protocol, settings)

    transform = artifact_path(descriptor['models'][0]['artifact'])
    transform.chmod(0o600)
    transform.write_bytes(b'corrupt synthetic model')
    nested_models = make_manifest('scores', protocol, trained['payload'])
    with pytest.raises(ValueError, match='Untrusted model artifact'):
        cluster_similarity(nested_models, features, protocol, settings)


def test_similarity_still_refuses_a_missing_feature_population(investigation_env):
    e = investigation_env
    protocol = e['protocol']
    features = make_manifest('features', protocol, dict(feature_partitions=[], edge_partitions=[], rule_candidates=[]))
    scores = make_manifest('scores', protocol, dict(model_artifacts=[], score_partitions=[], selection=[]))
    with pytest.raises(ValueError, match='Parquet population is empty'):
        cluster_similarity(scores, features, protocol, e['settings'])
