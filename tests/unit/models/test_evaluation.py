"""Breaks caught: in-sample promotion, unequal populations and incomplete review metrics."""
from copy import deepcopy
from pathlib import Path
import pytest
from fiscal_sentry.models.evaluation import compare_experiment, select_candidates
from fiscal_sentry.models.experiments import fit_and_score, read_json
from tests.unit.models.test_experiments import fixture, store


def comparison(tmp_path):
    train, hold, cfg, _, _ = fixture(tmp_path)
    run = fit_and_score(train, hold, cfg)
    model = select_candidates(run, 2, 'c'*64, [0.0, 1.0])
    payload = read_json(model['artifact'])
    root = Path(cfg['artifact_root'])
    payload['method'] = 'rule'
    payload['experiment_id'] = None
    selected = set(payload['candidates'])
    payload['candidates'] = [r['id'] for r in payload['population'] if r['id'] not in selected]
    payload['sensitivity'] = [{'name': 'strict', 'threshold': 1.0, 'candidates': payload['candidates'][:1]}]
    from fiscal_sentry.detection.registry import resolve_rule
    payload['experiment_artifact'] = None
    payload['baseline_rule'] = resolve_rule('R001', {'implementation_commit': 'f'*40})
    payload['baseline_artifact'] = store(root, {k: v for k, v in payload.items() if k != 'baseline_artifact'})
    rule = {'artifact': store(root, payload)}
    all_ids = [r['id'] for r in payload['population'] if r['id'] in selected] + payload['candidates']
    reviewed = {'contract_version': 1, 'activation': 'fixture', 'holdout_snapshot': hold['snapshot_id'],
        'protocol_hash': 'c'*64, 'scope': run['scope'], 'credible': True, 'independent': True,
        'outcomes': [{'id': id, 'disposition': 'actionable' if i < 2 else 'data_defect',
                      'minutes': 10.0, 'analyst': 'fictional-analyst', 'program_reviewer': 'fictional-reviewer'}
                     for i, id in enumerate(all_ids)],
        'policy': {'max_minutes_per_candidate': 20.0, 'max_data_defect_fraction': 0.5,
                   'sensitivity_reviewed': True, 'new_capability_justification': None},
        'manual_decision': None}
    return rule, model, {'artifact': store(root, reviewed)}, root, reviewed


def test_no_promotion_from_in_sample_score(tmp_path):
    rule, model, reviews, root, payload = comparison(tmp_path)
    payload['credible'] = False
    reviews = {'artifact': store(root, payload)}
    result = compare_experiment(rule, model, reviews)
    assert result['promotion_allowed'] is False
    assert result['fraud_probability'] is None
    assert result['status'] == 'experimental'
    assert result['metrics'] is None


def test_fixed_budget_metrics_and_manual_gate(tmp_path):
    rule, model, reviews, _, _ = comparison(tmp_path)
    result = compare_experiment(rule, model, reviews)
    assert result['metrics']['model']['actionable_yield'] == 1.0
    assert result['metrics']['rule']['actionable_yield'] == 0.0
    assert result['metrics']['model']['minutes_per_candidate'] == 10.0
    assert result['metrics']['rule']['data_defect_fraction'] == 1.0
    assert result['metrics']['model']['subgroup_coverage']['fictional-A'] == 0.5
    assert result['promotion_recommended'] is True
    assert result['promotion_allowed'] is False  # fictional reviews never activate a live model
    assert len(result['sensitivity']['model']) == 2


def test_repeated_execution(tmp_path):
    rule, model, reviews, _, _ = comparison(tmp_path)
    first = compare_experiment(rule, model, reviews)
    assert first == compare_experiment(rule, model, reviews)
    assert first['case_labels_changed'] is False


def test_changed_input_version(tmp_path):
    rule, model, reviews, root, payload = comparison(tmp_path)
    first = compare_experiment(rule, model, reviews)
    payload['outcomes'][0]['disposition'] = 'other'
    second = compare_experiment(rule, model, {'artifact': store(root, payload)})
    assert second['report_id'] != first['report_id']
    assert second['metrics']['model']['actionable_yield'] == 0.5


def test_partial_failure_is_visible(tmp_path):
    rule, model, reviews, root, payload = comparison(tmp_path)
    payload['outcomes'] = payload['outcomes'][:1]
    result = compare_experiment(rule, model, {'artifact': store(root, payload)})
    assert result['metrics'] is None
    assert result['status'] == 'experimental'
    assert 'incomplete_holdout_reviews' in result['reasons']
    bad = deepcopy(model)
    bad['artifact']['sha256'] = '0'*64
    with pytest.raises(Exception): compare_experiment(rule, bad, reviews)


@pytest.mark.parametrize('change', ['budget', 'scope', 'snapshot', 'protocol', 'duplicates', 'unknown_candidate', 'too_many', 'method'])
def test_comparison_rejects_mismatched_populations(tmp_path, change):
    rule, model, reviews, root, _ = comparison(tmp_path)
    payload = read_json(rule['artifact'])
    if change == 'budget': payload['budget'] = 1
    if change == 'scope': payload['scope']['cohort'] = 'wrong'
    if change == 'snapshot': payload['holdout_snapshot'] = 'd'*64
    if change == 'protocol': payload['protocol_hash'] = 'e'*64
    if change == 'duplicates': payload['candidates'] = [payload['candidates'][0]]*2
    if change == 'unknown_candidate': payload['candidates'][0] = 'unknown'
    if change == 'too_many': payload['candidates'] = [r['id'] for r in payload['population']]
    if change == 'method': payload['method'] = 'model'
    rule = {'artifact': store(root, payload)}
    with pytest.raises(ValueError): compare_experiment(rule, model, reviews)


@pytest.mark.parametrize('change', ['no_sensitivity', 'burden', 'same_reviewer', 'unreviewed', 'review_snapshot', 'duplicate_review'])
def test_promotion_requires_reviewed_basis(tmp_path, change):
    rule, model, reviews, root, payload = comparison(tmp_path)
    if change == 'no_sensitivity': payload['policy']['sensitivity_reviewed'] = False
    if change == 'burden': payload['policy']['max_minutes_per_candidate'] = 5.0
    if change == 'same_reviewer': payload['outcomes'][0]['program_reviewer'] = 'fictional-analyst'
    if change == 'unreviewed': payload['outcomes'][0]['disposition'] = 'unreviewed'
    if change == 'review_snapshot': payload['holdout_snapshot'] = 'd'*64
    if change == 'duplicate_review': payload['outcomes'].append(payload['outcomes'][0])
    if change in ['review_snapshot', 'duplicate_review']:
        with pytest.raises(ValueError): compare_experiment(rule, model, {'artifact': store(root, payload)})
    else:
        result = compare_experiment(rule, model, {'artifact': store(root, payload)})
        assert result['promotion_recommended'] is False
        assert result['promotion_allowed'] is False


def test_tampered_experiment_cannot_select(tmp_path):
    train, hold, cfg, _, _ = fixture(tmp_path)
    result = fit_and_score(train, hold, cfg)
    result['scores'][0]['anomaly_score'] = 99.0
    with pytest.raises(ValueError): select_candidates(result, 2, 'c'*64, [0.0])


def test_manual_decision_pins_basis_and_never_activates_fixture(tmp_path):
    rule, model, reviews, root, payload = comparison(tmp_path)
    first = compare_experiment(rule, model, reviews)
    payload['manual_decision'] = {'actor': 'fictional-authority', 'authority': 'model_promotion_reviewer',
        'decision': 'recommend', 'basis_hash': first['promotion_basis_hash'], 'rationale': 'Fictional review only.'}
    second = compare_experiment(rule, model, {'artifact': store(root, payload)})
    assert second['manual_decision']['decision'] == 'recommend'
    assert second['promotion_allowed'] is False
    payload['policy']['max_minutes_per_candidate'] = 21.0
    with pytest.raises(ValueError, match='stale'): compare_experiment(rule, model, {'artifact': store(root, payload)})


def test_zero_sensitivity_candidates_keep_unknown_yield(tmp_path):
    rule, model, reviews, _, _ = comparison(tmp_path)
    result = compare_experiment(rule, model, reviews)
    strict = result['sensitivity']['model'][1]['metrics']
    assert strict['reviewed'] == 0
    assert strict['actionable_yield'] is None
    assert strict['minutes_per_candidate'] is None
    assert strict['subgroup_coverage'] == {'fictional-A': 0.0, 'fictional-B': 0.0}


def test_corrupt_training_evidence_rejected_at_selection(tmp_path):
    train, hold, cfg, _, _ = fixture(tmp_path)
    result = fit_and_score(train, hold, cfg)
    from fiscal_sentry.storage.mounts import artifact_path
    artifact_path(train['artifact']).unlink()
    with pytest.raises(ValueError): select_candidates(result, 2, 'c'*64, [0.0])


@pytest.mark.parametrize('thresholds', [[[1.0]], [True], [float('nan')], [1.0, 1.0]])
def test_invalid_sensitivity_contract_rejected(tmp_path, thresholds):
    train, hold, cfg, _, _ = fixture(tmp_path)
    result = fit_and_score(train, hold, cfg)
    with pytest.raises(ValueError): select_candidates(result, 2, 'c'*64, thresholds)


def test_artifact_write_failure_never_returns_completed_report(tmp_path, monkeypatch):
    rule, model, reviews, _, _ = comparison(tmp_path)
    from fiscal_sentry.models import evaluation
    def fail(*args): raise OSError('fictional disk failure')
    monkeypatch.setattr(evaluation, 'persist', fail)
    with pytest.raises(OSError): compare_experiment(rule, model, reviews)


def test_baseline_configuration_change_invalidates_manual_decision(tmp_path):
    rule, model, reviews, root, payload = comparison(tmp_path)
    from fiscal_sentry.detection.registry import resolve_rule
    selection = read_json(rule['artifact'])
    selection['baseline_rule'] = resolve_rule('R001', {'implementation_commit': 'f'*40})
    selection['baseline_artifact'] = store(root, {k: v for k, v in selection.items() if k != 'baseline_artifact'})
    rule = {'artifact': store(root, selection)}
    first = compare_experiment(rule, model, reviews)
    payload['manual_decision'] = {'actor': 'fictional-authority', 'authority': 'model_promotion_reviewer',
        'decision': 'recommend', 'basis_hash': first['promotion_basis_hash'], 'rationale': 'Fictional review only.'}
    pinned_reviews = {'artifact': store(root, payload)}
    compare_experiment(rule, model, pinned_reviews)
    selection['baseline_rule'] = resolve_rule('R001', {'implementation_commit': 'f'*40, 'minimum_lines': 101})
    selection['baseline_artifact'] = store(root, {k: v for k, v in selection.items() if k != 'baseline_artifact'})
    changed_rule = {'artifact': store(root, selection)}
    assert read_json(changed_rule['artifact'])['candidates'] == read_json(rule['artifact'])['candidates']
    with pytest.raises(ValueError, match='stale'): compare_experiment(changed_rule, model, pinned_reviews)
    second = compare_experiment(changed_rule, model, reviews)
    assert second['report_id'] != first['report_id']
    assert second['promotion_basis_hash'] != first['promotion_basis_hash']


def test_data_defects_exceeding_actionable_yield_prevent_recommendation(tmp_path):
    rule, model, reviews, root, payload = comparison(tmp_path)
    a, b = read_json(rule['artifact']), read_json(model['artifact'])
    a['budget'] = b['budget'] = 3
    a['candidates'] = [r['id'] for r in a['population'] if r['id'] != b['candidates'][0]]
    run = read_json(b['experiment_artifact'])
    ranking = sorted(run['scores'], key=lambda x: (-x['anomaly_score'], x['id']))
    b['candidates'] = [r['id'] for r in ranking][:3]
    for scenario in b['sensitivity']:
        scenario['candidates'] = [r['id'] for r in ranking if r['anomaly_score'] >= scenario['threshold']][:3]
    if 'baseline_artifact' in a:
        a['baseline_artifact'] = store(root, {k: v for k, v in a.items() if k != 'baseline_artifact'})
    for row in payload['outcomes']:
        row['disposition'] = 'actionable' if row['id'] == b['candidates'][0] else 'data_defect'
    payload['policy']['max_data_defect_fraction'] = 1.0
    result = compare_experiment({'artifact': store(root, a)}, {'artifact': store(root, b)}, {'artifact': store(root, payload)})
    assert result['metrics']['model']['actionable_yield'] == pytest.approx(1/3)
    assert result['metrics']['model']['data_defect_fraction'] == pytest.approx(2/3)
    assert result['promotion_recommended'] is False
    assert 'data_defects_exceed_actionable_yield' in result['reasons']
