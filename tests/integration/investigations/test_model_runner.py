from copy import deepcopy
from bisect import bisect_right
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.io import store,load_json
from fraud_buster.investigations.hypotheses import FEATURES
from fraud_buster.storage.mounts import artifact_path


def synthetic_features(e,future=10.0,providers=100):
    rows=[]
    for i in range(providers):
        for month in ('2020-01','2021-01','2022-01','2024-01'):
            rows.append(dict(observation_id=f'{i:05}-{month}',billing_npi=f'provider-{i}',hcpcs='A',family='family',service_month=month,
                             eligibility='evaluable',period_status='primary_2018_2023' if month<'2024' else 'preliminary_2024',
                             **{k:float(i%13+1) if month<'2021' else future for k in FEATURES}))
    path=Path(e['settings']['build_root'])/'features-fixture.parquet';pq.write_table(pa.Table.from_pylist(rows),path)
    feature=store(path,e['settings']['artifact_root'])
    empty=Path(e['settings']['build_root'])/'empty.parquet';pq.write_table(pa.table({'observation_id':pa.array([],type=pa.string())}),empty)
    return make_manifest('features',e['protocol'],dict(feature_partitions=[feature],edge_partitions=[store(empty,e['settings']['artifact_root'])],rule_candidates=[store(empty,e['settings']['artifact_root'])]))


def run(e,**kw):
    from fraud_buster.investigations.model_runner import fit_score_population
    return fit_score_population(synthetic_features(e,**kw),e['protocol'],e['settings'])


def test_future_rows_cannot_fit_transform_or_reference_distribution(investigation_env):
    e=investigation_env;a=run(e);b=run(e,future=1e9)
    assert a['state']=='complete',a
    ma=load_json(a['payload']['model_artifacts'][0]);mb=load_json(b['payload']['model_artifacts'][0])
    assert ma['models'][0]['transform_hash']==mb['models'][0]['transform_hash']
    assert ma['models'][0]['training_ids']==mb['models'][0]['training_ids']
    assert ma['models'][0]['training_rows']==100
    reference = ma['models'][0]['rank_reference']
    assert reference == mb['models'][0]['rank_reference']
    assert reference['method'] == 'train_empirical_cdf_right_closed'
    scores = reference['scores']
    assert scores == sorted(scores) and len(scores) == 100
    for row in pq.read_table(artifact_path(a['payload']['score_partitions'][0])).to_pylist():
        assert row['anomaly_percentile'] == bisect_right(scores, row['anomaly_score']) / len(scores)


def test_all_eligible_rows_are_scored_not_only_training_sample(investigation_env):
    e=investigation_env;e['protocol']=e['prepare'](score_batch_rows=7,seed_budget=25)
    result=run(e)
    assert result['coverage']['scored_observations']==400
    assert sum(pq.read_metadata(artifact_path(a)).num_rows for a in result['payload']['score_partitions'])==400
    from fraud_buster.investigations.selections import selection_cohorts
    selection=list(selection_cohorts(result))
    assert sum(len(s['seeds']) for s in selection)==100
    assert sum(s['unselected_observations'] for s in selection)==300
    assert all(r['selection_reason']=='model_only' for s in selection for r in s['seeds'])


def test_model_loader_refuses_untrusted_or_corrupt_artifacts(investigation_env):
    from fraud_buster.investigations.model_runner import load_trusted_model
    e=investigation_env;r=run(e);m=load_json(r['payload']['model_artifacts'][0])['models'][0]
    assert load_trusted_model(m,e['settings']) is not None
    with pytest.raises(ValueError):load_trusted_model(m,e['settings']|{'artifact_root':e['settings']['build_root']})
    artifact_path(m['artifact']).chmod(0o600)
    artifact_path(m['artifact']).write_bytes(b'corrupt')
    with pytest.raises(ValueError):load_trusted_model(m,e['settings'])
    with pytest.raises(ValueError):load_trusted_model(m|{'features':list(reversed(FEATURES))},e['settings'])


def test_training_support_shortfall_is_explicit(investigation_env):
    result=run(investigation_env,providers=99)
    assert result['state']=='complete'
    assert 'insufficient_training_support' in result['reasons']
    assert result['coverage']['scored_observations']==0
    assert result['coverage']['not_evaluable_observations']==396


def test_all_missing_optional_training_feature_retains_missingness(investigation_env):
    from fraud_buster.investigations.model_runner import fit_score_population
    e=investigation_env;f=synthetic_features(e)
    rows=pq.read_table(artifact_path(f['payload']['feature_partitions'][0])).to_pylist()
    rows=[r|{'year_ratio':None} for r in rows]
    path=Path(e['settings']['build_root'])/'missing.parquet';pq.write_table(pa.Table.from_pylist(rows),path)
    f=make_manifest('features',e['protocol'],f['payload']|dict(feature_partitions=[store(path,e['settings']['artifact_root'])]))
    result=fit_score_population(f,e['protocol'],e['settings'])
    assert result['state']=='complete' and result['coverage']['scored_observations']==400


def test_entity_and_prepandemic_sensitivity_use_separate_train_only_models(investigation_env):
    from fraud_buster.investigations.model_runner import fit_score_population
    e=investigation_env;f=synthetic_features(e,providers=200)
    rows=pq.read_table(artifact_path(f['payload']['feature_partitions'][0])).to_pylist()
    rows=[r|dict(service_month='2019-01',observation_id=r['observation_id'].replace('2020','2019')) if r['service_month']=='2020-01' else r for r in rows]
    path=Path(e['settings']['build_root'])/'sensitivity.parquet';pq.write_table(pa.Table.from_pylist(rows),path)
    f=make_manifest('features',e['protocol'],f['payload']|dict(feature_partitions=[store(path,e['settings']['artifact_root'])]))
    result=fit_score_population(f,e['protocol'],e['settings']);metadata=load_json(result['payload']['model_artifacts'][0])['models'][0]
    assert metadata['sensitivity']['prepandemic']['status']=='evaluated'
    assert metadata['sensitivity']['billing_entity_holdout']['status']=='evaluated_billing_npi_groups'
    assert metadata['sensitivity']['billing_entity_holdout']['related_organization_groups']=='unqualified'
    scored=[r for a in result['payload']['score_partitions'] for r in pq.read_table(artifact_path(a)).to_pylist()]
    assert len(scored)==800
    assert all(r['prepandemic_score'] is None and r['entity_holdout_score'] is None for r in scored if r['training_member'])
    assert any(r['entity_holdout_score'] is not None for r in scored if not r['training_member'])
    assert metadata['sensitivity']['prepandemic']['scored_observations']==600


def partitioned_features(env):
    base = synthetic_features(env, providers=150)
    source = pq.read_table(artifact_path(base['payload']['feature_partitions'][0])).to_pylist()
    build = Path(env['settings']['build_root'])
    root = env['settings']['artifact_root']

    def write(name, rows):
        path = build / name
        pq.write_table(pa.Table.from_pylist(rows), path)
        return store(path, root)

    alpha, beta, sparse = (
        [row | {'family': family, 'observation_id': family + row['observation_id']} for row in source[:count]]
        for family, count in (('alpha', 600), ('beta', 600), ('sparse', 240))
    )
    for row in alpha + beta + sparse:
        if row['service_month'] == '2020-01':
            row['service_month'] = '2019-01'
    # Sparse providers occur in both partitions. The sum of per-file distinct
    # counts would incorrectly qualify the family.
    sparse_later_training = [
        row | {'service_month': '2020-01', 'observation_id': row['observation_id'] + '-later'}
        for row in sparse if row['service_month'] == '2019-01'
    ]
    rule_only = alpha[3] | {'observation_id': 'alpha-rule-only', 'eligibility': 'not_evaluable_history'}
    parts = [
        write('mixed-one.parquet', alpha[:300] + sparse),
        write('mixed-two.parquet', alpha[300:] + sparse_later_training + [rule_only]),
        write('beta.parquet', beta),
    ]
    rules = write('rules.parquet', [
        {key: row[key] for key in ('observation_id', 'family', 'service_month')}
        for row in [alpha[3], alpha[3], rule_only, sparse[1]]
    ])
    features = make_manifest('features', env['protocol'], base['payload'] |
                              {'feature_partitions': parts, 'rule_candidates': [rules]})
    return features, parts


def test_scoring_resumes_only_incomplete_families(investigation_env, monkeypatch):
    from fraud_buster.investigations import model_runner
    from fraud_buster.investigations.selections import selection_cohorts

    e = investigation_env
    e['protocol'] = e['prepare'](seed_budget=3)
    features, _ = partitioned_features(e)
    real_fit = model_runner.fitted_model
    fit_families = []

    def fit(rows, cfg):
        family = rows[0]['family']
        fit_families.append(family)
        if family == 'beta':
            raise RuntimeError('interrupted family')
        return real_fit(rows, cfg)

    monkeypatch.setattr(model_runner, 'fitted_model', fit)
    with pytest.raises(RuntimeError, match='interrupted family'):
        model_runner.fit_score_population(features, e['protocol'], e['settings'])
    assert fit_families.count('alpha') > 1

    def resume_fit(rows, cfg):
        assert rows[0]['family'] == 'beta', 'A completed family fit again'
        return real_fit(rows, cfg)

    monkeypatch.setattr(model_runner, 'fitted_model', resume_fit)
    resumed = model_runner.fit_score_population(features, e['protocol'], e['settings'])
    fresh_build = Path(e['settings']['build_root']) / 'fresh'
    fresh_build.mkdir()
    monkeypatch.setattr(model_runner, 'fitted_model', real_fit)
    uninterrupted = model_runner.fit_score_population(
        features, e['protocol'], e['settings'] | {'build_root': str(fresh_build)}
    )
    assert resumed == uninterrupted
    assert resumed['coverage']['scored_observations'] == 1200
    assert resumed['coverage']['not_evaluable_observations'] == 301
    assert resumed['coverage']['expected_partitions'] == resumed['coverage']['completed_partitions'] == 3
    selection = list(selection_cohorts(resumed))
    alpha_seeds = next(cohort for cohort in selection
                       if (cohort['family'], cohort['service_month']) == ('alpha', '2024-01'))
    assert alpha_seeds['eligible_observations'] == 151
    assert [seed['selection_reason'] for seed in alpha_seeds['seeds']] == [
        'deterministic_concern', 'model_only', 'model_only'
    ]
    sparse_seeds = next(cohort for cohort in selection if cohort['family'] == 'sparse')
    assert [(seed['selection_reason'], seed['anomaly_score']) for seed in sparse_seeds['seeds']] == [
        ('deterministic_concern', None)
    ]
    for artifact in resumed['payload']['model_artifacts']:
        metadata = load_json(artifact)['models'][0]
        assert metadata['training_rows'] == 150
        assert metadata['sensitivity']['prepandemic']['scored_observations'] == 450

    # A complete family checkpoint cannot override a corrupt predecessor.
    feature = artifact_path(features['payload']['feature_partitions'][0])
    feature.chmod(0o600)
    feature.write_bytes(b'corrupt')
    with pytest.raises(ValueError, match='Stage artifact integrity failed'):
        model_runner.fit_score_population(features, e['protocol'], e['settings'])


def test_inventory_limits_training_to_supported_family_files(investigation_env, monkeypatch):
    from fraud_buster.investigations import model_runner

    e = investigation_env
    features, parts = partitioned_features(e)
    real_query = model_runner.training_query
    real_parquet = model_runner.parquet_sql
    readers = []
    trained = []

    def training(family, cfg):
        trained.append(family)
        return real_query(family, cfg)

    def parquet(items):
        feature_ids = {item['sha256'] for item in parts}
        subset = {item['sha256'] for item in items} & feature_ids
        if subset:
            readers.append(subset)
        return real_parquet(items)

    monkeypatch.setattr(model_runner, 'training_query', training)
    monkeypatch.setattr(model_runner, 'parquet_sql', parquet)
    assert model_runner.fit_score_population(features, e['protocol'], e['settings'])['state'] == 'complete'
    assert trained == ['alpha', 'beta']
    assert {item['sha256'] for item in parts[:2]} in readers
    assert {item['sha256'] for item in parts} not in readers


def test_supervised_scoring_keeps_measurements_outside_semantic_manifest(investigation_env):
    import json
    from fraud_buster.investigations.model_runner import fit_score_population, fit_score_population_supervised

    e = investigation_env
    features = synthetic_features(e)
    expected = fit_score_population(features, e['protocol'], e['settings'])
    observed = fit_score_population_supervised(features, e['protocol'], e['settings'])
    assert expected == observed
    report, = Path(e['settings']['build_root']).glob('scores-attempt-*.json')
    measured = json.loads(report.read_bytes())
    assert measured['state'] == 'complete'
    assert measured['completed_families'] == measured['reused_families'] == 1
    assert measured['elapsed_seconds'] > 0
    assert measured['peak_rss_bytes'] > 0


def test_supervised_scoring_with_expired_allocation_is_not_complete(investigation_env):
    import time
    from fraud_buster.investigations.model_runner import fit_score_population_supervised

    e = investigation_env
    features = synthetic_features(e)
    result = fit_score_population_supervised(features, e['protocol'], e['settings'], deadline=time.monotonic() - 1)
    assert result['state'] == 'blocked'
    assert result['reasons'] == ['execution_deadline_exceeded']
    assert result['payload'] is None
    assert not list(Path(e['settings']['build_root']).glob('investigation-scores-*'))


def _checkpoint_key(e, features, family):
    from fraud_buster.investigations.checkpoints import execution_policy_id
    from fraud_buster.models.experiments import _model_lock

    protocol = e['protocol']
    return dict(stage='scores', family=family, config_hash=protocol['config_hash'], protocol_id=protocol['manifest_id'],
                predecessor_ids=[features['manifest_id']], source_commit=protocol['transform_commit'],
                dependency_lock_hash=protocol['dependency_lock_hash'], model_lock_hash=_model_lock()[0],
                execution_policy_hash=execution_policy_id(e['settings']))


def test_scoring_rejects_checkpoint_claiming_supported_family_is_unsupported(investigation_env):
    from fraud_buster.investigations.checkpoints import commit_unit
    from fraud_buster.investigations.model_runner import fit_score_population

    e = investigation_env
    features = synthetic_features(e)
    result = dict(status='unsupported', artifacts={key: [] for key in
                  ('model_artifacts', 'models', 'score_partitions', 'selection')},
                  counts=dict(eligible=400, scored=0, selected_scored=0, insufficient_history=0,
                              unsupported=400, training_providers=100))
    commit_unit(_checkpoint_key(e, features, 'family'), result, e['settings'])
    with pytest.raises(ValueError, match='sample support'):
        fit_score_population(features, e['protocol'], e['settings'])


@pytest.mark.parametrize('altered', [
    'score_partitions', 'model_artifacts', 'selection', 'training_ids', 'billing_npi', 'duplicate_score',
    'training_lock', 'sampling_probability', 'sensitivity_denominator', 'sensitivity_training_ids',
    'rank_method', 'linked_binary', 'selection_missing', 'selection_count', 'score_schema',
])
def test_scoring_rejects_digest_valid_checkpoint_with_wrong_provenance(investigation_env, altered):
    from fraud_buster.investigations.checkpoints import commit_unit, load_unit
    from fraud_buster.investigations.io import store_json
    from fraud_buster.investigations.model_runner import fit_score_population

    e = investigation_env
    features, _ = partitioned_features(e)
    fit_score_population(features, e['protocol'], e['settings'])
    alpha_key = _checkpoint_key(e, features, 'alpha')
    alpha = load_unit(alpha_key, e['settings'])
    beta = load_unit(_checkpoint_key(e, features, 'beta'), e['settings'])
    if altered in {'training_ids', 'training_lock', 'sampling_probability', 'sensitivity_denominator',
                   'sensitivity_training_ids', 'rank_method'}:
        metadata = load_json(alpha['artifacts']['model_artifacts'][0])
        model = metadata['models'][0]
        if altered == 'training_ids':
            model['training_ids'][0] = 'different-training-observation'
        elif altered == 'training_lock':
            metadata['model_lock_hash'] = '0' * 64
        elif altered == 'sampling_probability':
            model['sampling'][0]['inclusion_probability'] = 0.01
        elif altered == 'sensitivity_denominator':
            model['sensitivity']['prepandemic']['scored_observations'] += 1
        elif altered == 'sensitivity_training_ids':
            model['sensitivity']['prepandemic']['training_ids'][0] = 'different-sensitivity-observation'
        else:
            model['rank_reference']['method'] = 'different_method'
        alpha['artifacts']['model_artifacts'] = [store_json(metadata, e['settings'])]
    elif altered in {'billing_npi', 'duplicate_score', 'score_schema'}:
        original = pq.read_table(artifact_path(alpha['artifacts']['score_partitions'][0]))
        rows = original.to_pylist()
        if altered == 'billing_npi':
            rows[0]['billing_npi'] = 'wrong-provider'
        elif altered == 'duplicate_score':
            rows[0] = rows[1]
        changed = Path(e['settings']['build_root']) / 'changed-score.parquet'
        table = pa.Table.from_pylist(rows, schema=original.schema)
        if altered == 'score_schema':
            table = table.drop_columns(['anomaly_percentile'])
        pq.write_table(table, changed)
        alpha['artifacts']['score_partitions'] = [store(changed, e['settings']['artifact_root'])]
    elif altered == 'linked_binary':
        alpha['artifacts']['models'][0] = alpha['artifacts']['score_partitions'][0]
    elif altered == 'selection_missing':
        alpha['artifacts']['selection'] = []
    elif altered == 'selection_count':
        alpha['counts']['selected_scored'] -= 1
    else:
        alpha['artifacts'][altered] = beta['artifacts'][altered]
    alternate = Path(e['settings']['build_root']) / 'checkpoint-reuse'
    alternate.mkdir()
    settings = e['settings'] | {'build_root': str(alternate)}
    commit_unit(alpha_key, alpha, settings)
    with pytest.raises(ValueError, match='Scoring checkpoint'):
        fit_score_population(features, e['protocol'], settings)


def test_resume_accepts_real_training_provider_shortfall_after_capped_sampling(investigation_env):
    from fraud_buster.investigations.model_runner import fit_score_population

    e = investigation_env
    e['protocol'] = e['prepare'](max_training_rows=100)
    original = synthetic_features(e)
    rows = pq.read_table(artifact_path(original['payload']['feature_partitions'][0])).to_pylist()
    rows.extend(row | {'observation_id': row['observation_id'] + '-2019', 'service_month': '2019-01'}
                for row in list(rows) if row['service_month'] == '2020-01')
    path = Path(e['settings']['build_root']) / 'capped-training.parquet'
    pq.write_table(pa.Table.from_pylist(rows), path)
    features = make_manifest('features', e['protocol'], original['payload'] | {
        'feature_partitions': [store(path, e['settings']['artifact_root'])],
    })
    fresh = fit_score_population(features, e['protocol'], e['settings'])
    assert fresh['state'] == 'complete'
    assert fresh['coverage']['metrics']['unsupported_observations'] == 500
    assert fit_score_population(features, e['protocol'], e['settings']) == fresh


def test_documented_related_npis_share_holdout_fit_and_future_scores(investigation_env, monkeypatch):
    from fraud_buster.curation.common import npi
    from fraud_buster.investigations.checkpoints import commit_unit, load_unit
    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.investigations.evaluation import evaluate_campaign
    from fraud_buster.investigations.features import build_investigation_features
    from fraud_buster.investigations.model_runner import fit_score_population, heldout_entity
    from fraud_buster.investigations.protocol import freeze_protocol
    from fraud_buster.investigations.references import qualify_references
    from test_references import install_synthetic_curator, organization_record, organization_spec

    e = investigation_env
    install_synthetic_curator(e, monkeypatch)
    settings = e['settings']
    cfg = e['protocol']['payload']['config']
    candidates = [str(i) for i in range(1000000000, 1000000200) if npi(str(i))[1] == 'structurally_valid']
    pair = [next(n for n in candidates if heldout_entity(n, cfg['seed']) == expected) for expected in (False, True)]
    organization = organization_spec(e, [organization_record(e, *pair)])
    e['protocol'] = protocol = freeze_protocol(cfg | {'references': [*cfg['references'], organization]}, settings)
    refs = qualify_references(protocol, settings)
    qualified = qualify_population(protocol, settings)
    lineage_features = build_investigation_features(qualified, refs, protocol, settings)
    synthetic = synthetic_features(e, providers=200)
    source = pq.read_table(artifact_path(synthetic['payload']['feature_partitions'][0]))
    replace = dict(zip(('provider-0', 'provider-1'), pair, strict=True))
    rows = [row | {'billing_npi': replace.get(row['billing_npi'], row['billing_npi'])} for row in source.to_pylist()]
    fixture = Path(settings['build_root']) / 'related-provider-features.parquet'
    pq.write_table(pa.Table.from_pylist(rows, schema=source.schema), fixture)
    payload = synthetic['payload'] | {'feature_partitions': [store(fixture, settings['artifact_root'])]}
    feature = make_manifest('features', protocol, payload, inputs=lineage_features['input_ids'],
                            artifacts=[lineage_features['artifacts'][0], *[a for items in payload.values() for a in items]])

    scores = fit_score_population(feature, protocol, settings)
    descriptor = load_json(scores['payload']['model_artifacts'][0])['models'][0]
    sensitivity = descriptor['sensitivity']['billing_entity_holdout']
    score_table = pq.read_table(artifact_path(scores['payload']['score_partitions'][0]))
    score_rows = score_table.to_pylist()
    fit_ids = set(sensitivity['training_ids'])
    included = {row['billing_npi'] for row in score_rows if row['billing_npi'] in pair and row['observation_id'] in fit_ids}
    heldout = {row['billing_npi'] for row in score_rows if row['billing_npi'] in pair and row['entity_holdout_score'] is not None}
    assert (included, heldout) in [(set(pair), set()), (set(), set(pair))]
    assert sensitivity['related_organization_groups'] == 'partially_qualified'
    assert sensitivity['organization_group_coverage'] == {'grouped_observations': 8, 'ungrouped_observations': 792}
    group_artifact = refs['payload']['identity_facts'][-1]
    assert sensitivity['organization_group_artifact'] == group_artifact['sha256']
    assert sensitivity['organization_curator_key_fingerprint'] == load_json(group_artifact)['curator_key_fingerprint']
    assert fit_score_population(feature, protocol, settings) == scores
    with monkeypatch.context() as altered:
        altered.delenv('FRAUD_BUSTER_REFERENCE_CURATOR_PUBLIC_KEY')
        with pytest.raises(ValueError, match='group artifact differs from verified sources'):
            fit_score_population(feature, protocol, settings)
    assessments = make_manifest('assessments', protocol, dict(clusters=[], member_assessments=[]))
    evaluation = evaluate_campaign(feature, scores, assessments, refs, None, protocol, settings)
    metrics = load_json(evaluation['payload']['metrics'][0])
    assert metrics['sensitivity']['related_organization_groups'] == 'partially_qualified'
    assert metrics['sensitivity']['organization_group_coverage'] == sensitivity['organization_group_coverage']
    assert metrics['sensitivity']['documented_group_policy_cohorts'] == 1

    # Swap one verified member's score eligibility with another future row.
    # Counts and frozen training/selection metadata still match the real checkpoint.
    related = next(row for row in score_rows if row['billing_npi'] in pair and not row['training_member'])
    unrelated = next(row for row in score_rows if row['billing_npi'] not in pair and not row['training_member']
                     and (row['entity_holdout_score'] is None) != (related['entity_holdout_score'] is None))
    related['entity_holdout_score'], unrelated['entity_holdout_score'] = unrelated['entity_holdout_score'], related['entity_holdout_score']
    changed = Path(settings['build_root']) / 'wrong-group-eligibility.parquet'
    pq.write_table(pa.Table.from_pylist(score_rows, schema=score_table.schema), changed)
    key = _checkpoint_key(e, feature, 'family')
    checkpoint = load_unit(key, settings)
    checkpoint['artifacts']['score_partitions'] = [store(changed, settings['artifact_root'])]
    reuse = Path(settings['build_root']) / 'group-checkpoint-reuse'
    reuse.mkdir()
    reuse_settings = settings | {'build_root': str(reuse)}
    commit_unit(key, checkpoint, reuse_settings)
    with pytest.raises(ValueError, match='Scoring checkpoint.*holdout'):
        fit_score_population(feature, protocol, reuse_settings)
