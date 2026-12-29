import json
from copy import deepcopy

import pytest
from integration.deep_fixtures.handoffs import handoff_payload

from fraud_buster.deep_dive.handoffs import trace_handoffs
from fraud_buster.deep_dive.registry import draft_requests


def test_public_only_stops_before_identification_and_sending():
    request = draft_requests('lead')[0]
    assert request['status'] == 'draft' and not request['history']
    assert request['custodian'] is request['payer'] is None
    for item in (
        'source custodian',
        'contributing programs',
        'submission versions',
        'layouts',
        'conversion logs',
        'validation errors',
        'rejected records',
        'correction history',
        'publication filters',
    ):
        assert item in request['records']
    with pytest.raises(ValueError):
        trace_handoffs({}, 'a' * 64)


def test_synthetic_replay_recovers_all_ids_without_changing_billing():
    original = trace_handoffs(handoff_payload(), 'a' * 64)
    assert original['after'] is None and original['restored_ids'] is None
    frozen = deepcopy(original)
    payload = handoff_payload(corrected=True)
    result = trace_handoffs(payload, 'b' * 64, previous=original)
    assert result['classification'] == 'synthetic'
    assert frozen == original and result['prior_evidence_id'] == 'a' * 64
    assert result['first_loss'] == dict(
        stage='conversion',
        from_stage='submission',
        month='2022-12',
        program='program-A',
        payer='payer-A',
        lost=569,
        before_record='submission-2022-12',
        after_record='conversion-2022-12',
    )
    assert result['before'] == original['before'] == dict(lines=2439, usable=0)
    assert result['after'] == dict(lines=2439, usable=2439)
    assert result['restored_ids'] == result['residual_lines'] == 2439
    assert result['line_change'] == 0 and result['monthly_increase'] == 734.5
    assert result['comparison'] == dict(eligible=1, matching=1, incomplete=1, excluded=0, limitation=None)
    december = result['months'][6]
    assert december['month'] == '2022-12' and december['line_difference'] == 0
    first = december['contributors'][0]
    assert first['submission']['processed_on'] == '2023-03-01'
    assert first['submission']['usable'] == 569 and first['conversion']['missing'] == 569
    assert 'protected-' not in json.dumps(result)
    assert trace_handoffs(payload, 'b' * 64, previous=result) == result


def test_upstream_gap_and_partial_recovery():
    payload = handoff_payload(corrected=True)
    december = payload['contributors'][0]['months']['2022-12']
    december['submission'].update(usable=0, invalid=300, missing=269)
    december['replay'].update(usable=100, invalid=0, missing=469)
    result = trace_handoffs(payload, 'a' * 64)
    assert result['first_loss']['stage'] == 'submission'
    assert result['first_loss']['before_record'] is None
    assert result['after']['usable'] == result['restored_ids'] == 1970
    assert result['residual_lines'] == 2439


def test_publication_loss_and_missing_logs_remain_distinct():
    payload = handoff_payload()
    months = payload['contributors'][0]['months']
    for row in months.values():
        row['conversion'].update(usable=row['submission']['usable'], missing=0)
    assert trace_handoffs(payload, 'a' * 64)['first_loss']['stage'] == 'publication'
    for row in months.values():
        del row['conversion']
    result = trace_handoffs(payload, 'a' * 64)
    assert result['first_loss'] is None
    assert result['months'][6]['contributors'][0]['conversion'] is None
    assert result['before']['usable'] == 0
    del months['2022-12']
    result = trace_handoffs(payload, 'a' * 64)
    assert result['before']['lines'] is result['before']['usable'] is None
    assert result['months'][6]['line_difference'] is None


def test_distinct_population_or_unmatched_lines_preclude_attribution():
    payload = handoff_payload()
    for row in payload['contributors'][0]['months'].values():
        row['conversion'].update(population='different')
    assert trace_handoffs(payload, 'a' * 64)['first_loss'] is None
    for row in payload['contributors'][0]['months'].values():
        row['conversion'].update(population=row['submission']['population'], unmatched=1, withheld=2)
    assert trace_handoffs(payload, 'a' * 64)['first_loss'] is None


def test_two_contributors_reconcile_with_explicit_unknowns():
    payload = handoff_payload()
    other = deepcopy(payload['contributors'][0])
    other.update(program='program-B', payer='payer-B')
    payload['contributors'].append(other)
    for m, row in other['months'].items():
        for stage, item in row.items():
            primary = payload['contributors'][0]['months'][m][stage]
            key = 'usable' if primary['usable'] else 'missing'
            primary['lines'] -= 1
            primary[key] -= 1
            item.update(lines=1, **{key: 1})
    result = trace_handoffs(payload, 'a' * 64)
    assert all(m['line_difference'] == 0 for m in result['months'])
    assert result['before']['lines'] == 2439 and result['before']['usable'] == 0
    other['months']['2022-12']['publication'].update(lines=0, missing=0, withheld=1, unmatched=2)
    partial = trace_handoffs(payload, 'a' * 64)['months'][6]
    assert partial['line_difference'] == -1
    assert partial['publication']['withheld'] == 1 and partial['publication']['unmatched'] == 2
    del other['months']['2022-12']['publication']
    absent = trace_handoffs(payload, 'a' * 64)['months'][6]
    assert absent['publication'] is None and absent['line_difference'] is None
    assert absent['contributors'][0]['publication']['lines'] == 568


def test_peer_eligibility_excludes_different_system_and_target_and_exposes_denominator():
    payload = handoff_payload()
    peer = payload['peers'][0]
    payload['peers'].extend(
        [peer | dict(system='elsewhere', biller='x'), peer | dict(biller=payload['target'])]
    )
    peer['months']['2022-12']['usable'] = 2
    comparison = trace_handoffs(payload, 'a' * 64)['comparison']
    assert comparison == dict(eligible=1, matching=0, incomplete=1, excluded=2, limitation=None)
    peer['months']['2022-12'] = dict(lines=0, usable=0)
    comparison = trace_handoffs(payload, 'a' * 64)['comparison']
    assert comparison['eligible'] == 0 and comparison['incomplete'] == 2 and comparison['limitation']


def test_correction_cannot_overwrite_original_facts_or_reuse_version():
    before = trace_handoffs(handoff_payload(), 'a' * 64)
    corrected = handoff_payload(corrected=True)
    corrected['contributors'][0]['months']['2022-12']['submission'].update(usable=568, missing=1)
    for candidate in (
        corrected,
        handoff_payload(),
        handoff_payload(True) | dict(source_version='v1'),
        handoff_payload(True) | dict(replay_version='layout-1'),
    ):
        with pytest.raises(ValueError):
            trace_handoffs(candidate, 'b' * 64, previous=before)


@pytest.mark.parametrize(
    'change',
    [
        dict(lines=-1),
        dict(usable=570),
        dict(invalid=2),
        dict(lines=True),
        dict(record='https://secret'),
        dict(raw='secret'),
        dict(processed_on='2018-01-01'),
        dict(processed_on='2023-04-20'),
        dict(processed_on='2023-02-31'),
        dict(processed_on='20230301'),
    ],
)
def test_invalid_handoff_rows_are_rejected_without_echo(change):
    payload = handoff_payload(True)
    payload['contributors'][0]['months']['2022-12']['conversion'].update(change)
    with pytest.raises(ValueError) as exc:
        trace_handoffs(payload, 'a' * 64)
    assert 'secret' not in str(exc.value)


def test_invalid_replay_population_and_duplicate_histories_are_rejected():
    payload = handoff_payload(True)
    for key in ('contributors', 'peers'):
        with pytest.raises(ValueError):
            trace_handoffs(payload | {key: payload[key] * 2}, 'a' * 64)
    with pytest.raises(ValueError):
        trace_handoffs(payload | dict(replay_version=None), 'a' * 64)
    with pytest.raises(ValueError):
        trace_handoffs(handoff_payload() | dict(replay_version='layout-2'), 'a' * 64)
    for change in (dict(population='other'), dict(lines=570, usable=570), dict(record='publication-2022-12')):
        bad = deepcopy(payload)
        bad['contributors'][0]['months']['2022-12']['replay'].update(change)
        with pytest.raises(ValueError):
            trace_handoffs(bad, 'a' * 64)
    payload['contributors'][0]['months']['2023-03'] = {}
    with pytest.raises(ValueError):
        trace_handoffs(payload, 'a' * 64)


def test_incomplete_replay_withholds_totals_instead_of_counting_missing_as_zero():
    payload = handoff_payload(True)
    del payload['contributors'][0]['months']['2022-12']['replay']
    result = trace_handoffs(payload, 'a' * 64)
    assert result['after'] == dict(usable=None, lines=None)
    assert result['line_change'] is result['monthly_increase'] is result['restored_ids'] is None
