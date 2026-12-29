import json

import pytest

from fraud_buster.deep_dive.payments import MONTHS
from fraud_buster.deep_dive.volume import analyze
from tests.integration.deep_fixtures.payments import claims, event, line
from tests.integration.deep_fixtures.volume import growth, observation


def test_all_nine_months_split_without_new_units_or_service_dates():
    result = analyze(claims('split'), growth('split'))
    assert [m['month'] for m in result['months']] == list(MONTHS)
    assert result['baseline'] == dict(months=6, paid_lines=2, standardized_lines=2, covered_units=8,
                                      distinct_service_dates=2, recipients=2)
    for m in result['months']:
        assert m['covered_units'] == 8 and m['standardized_lines'] == 2
        assert m['recipients'] == m['distinct_service_dates'] == 2
        assert m['net_paid_cents'] == 16000
        assert m['payers'] == [dict(program='program-A', payer='payer-A', complete=True)]
        assert m['clinician_known_lines'] == m['clinician_denominator'] == m['paid_lines']
        if m['period'] == 'surge':
            assert m['paid_lines'] == m['bundled_lines'] == 8
            assert m['residual_increase_units'] == 0 and m['explanation'] == 'line_splitting_supported'
    assert not result['duplicates']
    assert result['alternatives'][2]['status'] == 'unchanged'


def test_dated_expansion_counts_each_line_once_and_preserves_contradictions():
    evidence = growth('expansion')
    result = analyze(claims('expansion'), evidence)
    for row in result['months'][6:]:
        assert row['explanation'] == 'expansion_supported' and row['linked_expansion_units'] == 8
        assert row['residual_increase_units'] == 0 and row['clinician_count'] == 4
    for factor in ('staffing', 'patients'):
        evidence['observations'].append(observation(factor, 'contradicted', effective_end='2022-12-31'))
    disputed = analyze(claims('expansion'), evidence)
    assert disputed['months'][6]['residual_increase_units'] == 8
    assert disputed['months'][7]['residual_increase_units'] == 0
    assert [r['status'] for r in disputed['alternatives'] if r['factor'] == 'patients'] == [
        'supported', 'contradicted',
    ]


def test_clinician_restoration_does_not_explain_units_and_modifiers_can_change():
    batch = claims('unexplained')
    batch['lines'][-1]['modifiers'] = ['GP', '59']
    result = analyze(batch, growth('unexplained'))
    assert result['months'][-1]['modifier_mix_changed']
    assert result['alternatives'][0]['status'] == 'unavailable'
    for m in result['months'][6:]:
        assert m['explanation'] == 'unexplained_growth' and m['residual_increase_units'] == 8
        assert m['clinician_known_lines'] == m['paid_lines']


def test_duplicates_exclude_replacements_repeats_and_verified_encounters():
    batch = claims()
    batch['lines'].append(line(99) | dict(events=[event(1, 'submitted'), event(2, 'denied')]))
    rows = [r for r in batch['lines'] if r['service_date'] == '2022-12-01']
    evidence = growth()
    evidence['observations'].append(observation('staffing', line_ids=[rows[1]['line_id']]))
    result = analyze(batch, evidence)
    dec = result['months'][6]
    assert dec['submitted_lines'] == 7 and dec['paid_lines'] == 5
    assert dec['replacement_chains'] == dec['repeated_submissions'] == 1
    assert dec['linked_expansion_units'] == 0
    candidate, = result['duplicates']
    assert candidate['line_ids'] == [rows[0]['line_id'], rows[1]['line_id']]
    assert candidate['action'] == 'review' and candidate['reason'] and candidate['could_disprove']
    assert 'protected-' not in json.dumps(result)
    rows[0]['encounter_key'] = 'first-session'
    rows[1]['encounter_key'] = 'second-session'
    distinct = analyze(batch, evidence)
    assert distinct['months'][6]['distinct_same_day'] == 2 and distinct['duplicates'] == []


def test_possible_splitting_requires_dated_corroboration():
    result = analyze(claims('split'), growth())
    assert result['months'][6]['explanation'] == 'possible_line_splitting'
    assert result['duplicates']
    batch = claims('split')
    batch['lines'] = [r for r in batch['lines'] if r['service_date'][:7] != '2023-01']
    assert analyze(batch, growth())['months'][7]['explanation'] == 'no_unit_increase'


def test_public_only_and_incomplete_payers_do_not_guess():
    public = analyze(None, None)
    assert public['months'] == [] and public['status'] == 'claims_unavailable'
    batch = claims()
    batch['coverage'][1]['complete'] = False
    batch['coverage'].append(batch['coverage'][-1] | dict(payer='payer-B'))
    batch['lines'][-1]['clinician_key'] = None
    result = analyze(batch, growth() | dict(linked_recipients=False, linked_clinicians=False))
    assert result['baseline']['covered_units'] is None
    feb = result['months'][-1]
    assert feb['recipients'] is feb['clinician_count'] is feb['residual_increase_units'] is None
    assert feb['clinician_known_lines'] == 4 and feb['duplicate_check_unknown'] == 1
    assert feb['explanation'] == 'insufficient_evidence'


@pytest.mark.parametrize('invalid', [
    observation('staffing', effective_end='2022-10-31'), observation('staffing', citation=None),
    observation('policy', line_ids=['ln_000000000001']), observation('clinics', line_ids=['ln_999999999999']),
])
def test_invalid_scope_or_version_rejected(invalid):
    with pytest.raises(ValueError):
        analyze(claims(), growth() | dict(observations=[invalid]))
    with pytest.raises(ValueError, match='version'):
        analyze(claims(), growth() | dict(claims_version='v2'))
