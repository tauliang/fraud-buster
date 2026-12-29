"""All outcomes and ranks in this module are synthetic."""

import duckdb
import pyarrow as pa
import pytest

from fraud_buster.detection.registry import resolve_rule
from fraud_buster.playbook.review import replay_growth, select_workload, choose_vintage
from fraud_buster.playbook.review_metrics import summarize

RULE = resolve_rule('R001', dict(implementation_commit='d' * 40))


@pytest.mark.parametrize(
    'baseline,minimum,expected',
    [
        (25, 100, 'completed_without_signals'),
        (20, 99, 'completed_without_signals'),
        (20, 100, 'completed_with_signals'),
        (0, 100, 'not_evaluable'),
    ],
)
def test_identical_inputs_through_configured_and_batch_predicates(baseline, minimum, expected):
    counts = {f'2022-{i:02}': (baseline if i <= 6 else minimum) for i in range(1, 10)}
    assert replay_growth(counts, '2022-09', RULE)['outcome'] == expected
    for month in counts:
        assert (
            replay_growth({k: v for k, v in counts.items() if k != month}, '2022-09', RULE)['outcome']
            == 'not_evaluable'
        )


def test_non_replayable_config_fails():
    rule = resolve_rule('R001', RULE['config'] | dict(minimum_lines=99))
    with pytest.raises(ValueError, match='batch'):
        replay_growth({}, '2022-09', rule)


def test_cutoff_freezes_source_and_model_even_with_late_correction():
    original = dict(release_date='2023-04-01', as_of='2023-04-02', inputs='before')
    correction = dict(release_date='2023-04-03', as_of='2023-04-03', inputs='corrected')
    late = dict(release_date='2023-04-01', as_of='2023-04-03', inputs='later enforcement')
    cutoff = '2023-04-02'
    assert choose_vintage([original], cutoff) == choose_vintage([correction, original, late], cutoff)
    assert choose_vintage([correction], cutoff)['mode'] == 'retrospective'
    assert choose_vintage([original, correction], '2023-04-04')['vintage'] == correction
    with pytest.raises(ValueError):
        choose_vintage([], cutoff)


def selection(other_flags=()):
    rows = [
        dict(
            observation_id=f'obs{i}',
            billing_npi=f'p{i}',
            hcpcs='B0002' if i % 10 == 1 else 'A0001',
            service_month='2022-01',
            family='code',
            baseline_twice=250 if i % 7 == 1 else 50,
            minimum_scoring_lines=1000 if i < 23 else 50,
            minimum_ratio=40 - i / 100,
            anomaly_percentile=1 - i / 100,
            flagged=i < 23,
        )
        for i in range(90)
    ]
    # A larger score for a later observation on one provider must not create a second slot.
    rows.append(rows[60] | dict(observation_id='obs60b', service_month='2022-02', anomaly_percentile=0.1))
    with duckdb.connect() as db:
        db.register('candidates', pa.Table.from_pylist(rows[::-1]))
        db.register('deterministic', pa.table({'billing_npi': pa.array(other_flags, type=pa.string())}))
        return select_workload(
            db, ['p0'], {'p0': 'curated', 'p2': 'curated', 'p4': 'related', 'p3': 'related'}, 77
        )


def test_stratification_exclusions_overlap_and_recorded_shortfalls():
    workload = selection()
    assert workload == selection()
    arms = workload['groups']
    assert [len(arms[group]) for group in ('baseline', 'model', 'borderline', 'controls')] == [20, 20, 10, 10]
    assert all(v == 0 for v in workload['shortfall'].values())
    selected = workload['observations']
    assert not {'p0', 'p2'} & {x['billing_npi'] for x in selected.values()}
    assert {selected[i]['identity_group'] for i in ('obs3', 'obs4')} == {'related'}
    assert set(workload['overlap']) == set(arms['baseline']) & set(arms['model'])
    assert len({(selected[i]['hcpcs'], selected[i]['baseline_twice']) for i in arms['model'][:4]}) == 4
    assert not any(selected[i]['flagged'] for i in arms['controls'])
    assert not set(arms['controls']) & set(arms['model'] + arms['borderline'])


def test_dated_exclusion_is_neither_a_control_nor_an_incremental_model_discovery():
    original = selection()
    pick = original['groups']['controls'][0]
    model = next(k for k in original['groups']['model'] if not original['observations'][k]['flagged'])
    updated = selection([original['observations'][k]['billing_npi'] for k in (pick, model)])
    assert pick not in updated['groups']['controls']
    assert updated['control_population'] == original['control_population'] - 1
    assert updated['observations'][model]['any_flag']
    assert updated['groups']['baseline'] == original['groups']['baseline']


def test_unavailable_pending_agreement_disagreement_time_and_no_implicit_negatives():
    workload = selection()
    report = summarize(workload, {}, [], 1200)
    assert report['status'] == 'shadow'
    empty = report['groups']['model']
    assert empty['selected'] == empty['unavailable'] == 20
    assert all(
        empty[f] is None
        for f in ('initial_agreement', 'median_seconds', 'unresolved_share', 'concerns_per_hour')
    )
    evidence = {
        key: dict(
            outcomes=['explained', 'explained'], seconds=120, reviewers=['r1', 'r2'], corroborated=False
        )
        for key in workload['observations']
    }
    keys = workload['groups']['baseline']
    for k in ('obs3', 'obs4'):
        evidence[k].update(outcomes=['supported_concern'] * 2, corroborated=True)
    evidence[keys[0]].update(outcomes=['unresolved'] * 2, seconds=180)
    evidence[keys[4]].update(outcomes=['explained', 'data_defect'], adjudicated='data_defect')
    evidence[keys[5]].update(outcomes=[], seconds=30)
    del evidence[keys[6]]
    report = summarize(workload, evidence, [], 1200)
    m = report['groups']['baseline']
    assert (m['selected'], m['reviewed'], m['pending'], m['unavailable']) == (20, 18, 1, 1)
    assert m['initial_agreement'] == 17 / 18 and m['unresolved_share'] == 1 / 18
    assert m['data_defects'] == 1 and m['supported_concerns'] == 1
    assert m['review_seconds'] == 18 * 120 + 60 + 30 and m['median_seconds'] == 120
    assert m['concerns_per_hour'] == 3600 / m['review_seconds']
    assert {'missing_evidence', 'review_budget_incomplete', 'workload_limit_exceeded'} <= set(
        report['reasons']
    )


def test_pilot_only_when_all_existing_and_new_gates_pass():
    workload = selection()
    for row in workload['observations'].values():
        row['identity_group'] = row['billing_npi']
    evidence = {
        key: dict(outcomes=['explained'] * 2, seconds=120, reviewers=['r1', 'r2'], corroborated=False)
        for key in workload['observations']
    }
    model_only = next(k for k in workload['groups']['model'] if not workload['observations'][k]['flagged'])
    evidence[model_only].update(outcomes=['supported_concern'] * 2, corroborated=True)
    cases = [dict(npi=f'known{i}', eligible=True, observable=True, split='test') for i in range(5)]
    report = summarize(workload, evidence, cases, 3000)
    assert report['status'] == 'pilot_consideration_only'
    assert summarize(workload, evidence, cases, 2200)['status'] == 'shadow'
    assert summarize(workload, evidence, cases, 3000, ['retrospective'])['status'] == 'shadow'
    leak = cases + [cases[0] | dict(split='development')]
    assert 'benchmark_entity_leakage' in summarize(workload, evidence, leak, 3000)['reasons']
    workload['observations'][model_only]['any_flag'] = True
    assert 'no_incremental_supported_model_only_lead' in summarize(workload, evidence, cases, 3000)['reasons']
    workload['observations'][model_only]['any_flag'] = False
    evidence[model_only]['corroborated'] = False
    assert 'no_incremental_supported_model_only_lead' in summarize(workload, evidence, cases, 3000)['reasons']


def test_screening_receipt_is_mandatory_and_pinned_for_live_studies():
    from fraud_buster.contracts.errors import IntegrityFailure
    from fraud_buster.contracts.identity import canonical_id
    from fraud_buster.playbook.review import _exclusions
    from fraud_buster.curation.common import npi

    names = [str(i) for i in range(1000000000, 1000000300) if npi(str(i))[1] == 'structurally_valid'][:24]
    records = [dict(record=dict(npi=name)) for name in names]
    basis = dict(records=records)
    receipt = dict(
        state='complete',
        importer='screening_intake_v1',
        selection_basis=basis,
        selection_id=canonical_id('screening_selection_v1', basis),
    )
    assert _exclusions(receipt, False) == names
    records.pop()
    with pytest.raises(IntegrityFailure):
        _exclusions(receipt, False)


def test_sql_regression_and_invalid_date_are_visible(monkeypatch):
    from fraud_buster.contracts.errors import IntegrityFailure

    monkeypatch.setattr('fraud_buster.playbook.review.GROWTH', 'FALSE')
    with pytest.raises(IntegrityFailure):
        replay_growth({f'2022-{i:02}': 20 if i <= 6 else 120 for i in range(1, 10)}, '2022-09', RULE)
    with pytest.raises(ValueError):
        choose_vintage([dict(release_date='20230202', as_of='2023-02-02')], '2023-05-01')


def test_related_providers_leave_entity_shortfall():
    workload = selection()
    report = summarize(workload, {}, [], 3000)
    assert report['groups']['baseline']['entity_shortfall'] == 1
    assert report['groups']['baseline']['selected_entities'] == 19
    assert 'entity_budget_incomplete' in report['reasons']
