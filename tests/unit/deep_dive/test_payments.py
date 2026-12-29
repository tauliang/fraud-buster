from copy import deepcopy
import json

import pytest

from fraud_buster.deep_dive.payments import MONTHS, reconcile
from tests.integration.deep_fixtures.payments import claims, event, line


def ledger(*rows):
    return claims() | dict(lines=list(rows), published=dict.fromkeys(MONTHS, None))


def test_full_reversal_replacement_and_duplicate_feed_do_not_compound():
    batch = claims()
    initial = reconcile(batch)
    assert initial['lines'][0] == dict(
        line_id='ln_000000000001', month='2022-12', submissions=2, status='paid',
        net_paid_cents=8000, adjustment_cents=-10000, units=4, reason=None,
    )
    batch['lines'] += deepcopy(batch['lines'])
    batch['lines'].reverse()
    for row in batch['lines']:
        row['events'].reverse()
    assert reconcile(batch) == initial
    output = json.dumps(initial)
    for token in ('protected-', 'synthetic-biller', 'evt-', '2022-12-01', 'line-1', 'GP'):
        assert token not in output


def test_final_decisions_unit_counts_release_filter_and_late_correction():
    full = line(1)
    full['events'].append(event(3, 'reversed', 8000))
    partial = line(2)
    partial['events'].append(event(3, 'reversed', 2001, 3))
    void = line(3) | dict(release='filtered')
    void['events'].append(event(3, 'voided'))
    denied = line(4) | dict(release='withheld', events=[event(1, 'submitted'), event(2, 'denied')])
    batch = ledger(full, partial, void, denied)
    batch['published']['2022-12'] = 3
    prior = reconcile(batch)
    month = prior['months'][6]
    assert [month[k] for k in ('paid_lines', 'denied_lines', 'voided_lines', 'reversed_lines')] == [1] * 4
    assert month['net_paid_cents'] == 5999 and month['reversed_cents'] == 18001
    assert month['covered_units'] == 3 and month['submitted_lines'] == 4
    assert month['distinct_service_dates'] == 1 and month['distinct_claims'] == 4
    assert month['release_counts'] == dict(included=2, filtered=1, withheld=1, unlinked=0)
    assert month['published_gap'] == 1
    assert prior['months'][0]['published_gap'] is None

    partial['events'].append(event(4, 'corrected', 3999, 2, '2025-12-31'))
    updated = reconcile(batch | dict(source_version='v2'))
    assert updated['reconciliation_id'] != prior['reconciliation_id']
    assert updated['source_version'] == 'v2' and updated['months'][6]['net_paid_cents'] == 3999
    assert month['net_paid_cents'] == 5999


def test_overlap_of_local_keys_safe_and_unresolved_cross_payer_match_excluded():
    a = line(1)
    b = deepcopy(a) | dict(line_id='ln_000000000002', program='other', payer='second')
    batch = ledger(a, b)
    batch['coverage'].append(batch['coverage'][6] | dict(program='other', payer='second'))
    month = reconcile(batch)['months'][6]
    assert month['distinct_claims'] == 2 and month['net_paid_cents'] == 16000
    assert [p['net_paid_cents'] for p in month['payers']] == [8000, 8000]
    a['cross_payer_match'] = b['cross_payer_match'] = 'shared-unconfirmed'
    month = reconcile(batch)['months'][6]
    assert month['unresolved_lines'] == 2 and month['net_paid_cents'] is None


def test_conflicts_and_missing_original_stay_visible_without_money():
    a, b, c = line(1), line(2), line(3)
    original = reconcile(ledger(a, b, c))
    c['events'].pop(0)
    b['events'].append(event(2, 'paid', 5000, 4))
    result = reconcile(ledger(a, b, c, a | dict(units=5)))
    assert result['reconciliation_id'] != original['reconciliation_id']
    assert [r['reason'] for r in result['lines']] == [
        'conflicting_line_version', 'conflicting_event_version', 'missing_original',
    ]
    month = result['months'][6]
    assert month['unresolved_lines'] == 2 and month['unmatched_lines'] == 1
    assert month['net_paid_cents'] is month['reversed_cents'] is None


@pytest.mark.parametrize('events,reason', [
    ([], 'awaiting_decision'),
    ([event(2, 'submitted')], 'repeated_original'),
    ([event(2, 'paid', 3000, 5)], 'incompatible_units'),
    ([event(2, 'denied', 5)], 'nonzero_inactive_line'),
    ([event(2, 'reversed', 8000)], 'unmatched_reversal'),
    ([event(2, 'paid', 8000, 0)], 'payment_unit_mismatch'),
    ([event(2, 'paid', 8000, 4), event(3, 'paid', 500, 1)], 'multiple_payments'),
    ([event(2, 'paid', 8000, 4), event(3, 'denied')], 'conflicting_decision'),
    ([event(3, 'paid', 8000, 4)], 'broken_lineage'),
    ([event(2, 'paid', 8000, 4) | dict(previous='no-such-event')], 'broken_lineage'),
    ([event(2, 'paid', 8000, 4, '2023-01-01')], 'broken_lineage'),
])
def test_ambiguous_chains(events, reason):
    row = line(1) | dict(events=[event(1, 'submitted'), *events])
    result = reconcile(ledger(row))['lines'][0]
    assert result['status'] == 'unresolved' and result['reason'] == reason


@pytest.mark.parametrize('change', [dict(policy_version=None), dict(complete=False)])
def test_missing_policy_or_incomplete_source(change):
    batch = ledger(line(1))
    batch['coverage'][6].update(change)
    result = reconcile(batch)
    assert result['lines'][0]['net_paid_cents'] is result['lines'][0]['adjustment_cents'] is None
    assert result['months'][6]['net_paid_cents'] is None
    assert result['months'][0]['net_paid_cents'] == 0


def test_invalid_inputs_fail_with_sanitized_reason():
    batch = ledger(line(1))
    for data in (
        batch | dict(contract_version=True), batch | dict(currency='EUR'),
        batch | dict(published={'private-patient': -3}), batch | dict(published={}),
        batch | dict(as_of='20250301'), batch | dict(as_of='2022-12-31'),
        batch | dict(coverage=batch['coverage'] * 2),
        ledger(line(1) | {'private-patient': 'secret'}), ledger(line(1) | dict(code='bad')),
        ledger(line(1) | dict(biller_key='other')), ledger(line(1) | dict(units=True)),
        ledger(line(1) | dict(events=[event(1, 'paid', 0.01)])),
        ledger(line(1), line(1) | dict(line_id='ln_012345678901')),
        ledger(line(1), line(1) | dict(claim_key='other')),
    ):
        with pytest.raises(ValueError) as error:
            reconcile(data)
        assert 'private-patient' not in str(error.value) and 'secret' not in str(error.value)
