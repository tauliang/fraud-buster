"""Behavioral tests for the exception list and server-side enforcement."""
from copy import deepcopy

import pytest

from fraud_buster.contracts.errors import IdempotencyConflict, IntegrityFailure

CASE = dict(case_id='a', version=3, state='in_review', assignee='owner')
FACT = dict(id='1' * 64, kind='counts', edition='release-a', data={'count': 5})
PACKET = dict(case_id='a', version=3, packet_id='packet', facts=[FACT], gaps=[])
RESULT = dict(kind='change', question='volume', code='97530', status='supported', evidence_refs=[FACT['id']])
PAYMENT = dict(status='reconciled', unresolved=0, verified_cents=20, groups=[], roots=[])
LINKS = dict(status='available', matches=[])


@pytest.fixture(autouse=True)
def pinned(monkeypatch):
    # Synthetic facts isolate policy evaluation from the packet encoder.
    monkeypatch.setattr('fraud_buster.automation.quality.verify_packet', lambda value: value.get("packet_id")=="packet")


def grade(case=None, packet=None, checks=None, payments=None, links=None, requests=None, **ctx):
    from fraud_buster.automation.quality import check
    return check(case or CASE, packet or PACKET, dict(checks=[RESULT] if checks is None else checks),
                 requests or [], payments or PAYMENT, links or LINKS, context=ctx)


def codes(result):
    return {item['code'] for item in result['checks']}


def test_checked_packet_remains_an_unsigned_preparation_and_actions_require_current_integrity():
    good = grade()
    from fraud_buster.automation.quality import require
    assert good['status'] == 'clear' and not good['checks'] and good['metrics']['executed'] >= 8
    assert 'approved' not in good and good == grade()
    require(good)
    with pytest.raises(IntegrityFailure):
        require(good | dict(policy_version='old'))
    blocked = grade(packet=PACKET | dict(case_id='another'))
    with pytest.raises(IdempotencyConflict):
        require(blocked)
    with pytest.raises(IntegrityFailure):
        require(blocked | dict(checks=[], blocked=False))
    with pytest.raises(IntegrityFailure):
        require(None)


@pytest.mark.parametrize('arguments,code', [
    (dict(case=CASE | dict(signals=[dict(bundle={})])), 'integrity'),
    (dict(scope_verified=False), 'scope'),
    (dict(integrity_verified=False), 'integrity'),
    (dict(independence_verified=False), 'independence'),
    (dict(review_stale=True), 'approval'),
    (dict(case=CASE | dict(state='ready_for_external_review')), 'approval'),
    (dict(case=CASE | dict(state='closed', disposition='invalid')), 'disposition'),
    (dict(case=CASE | dict(state='open', disposition='no_issue')), 'disposition'),
    (dict(duplicate_case_id='a', disposition='duplicate'), 'disposition'),
    (dict(packet=PACKET | dict(facts=[FACT, FACT])), 'integrity'),
    (dict(packet=PACKET | dict(version=4)), 'integrity'),
    (dict(checks=[RESULT | dict(evidence_refs=['forged'])]), 'citation'),
    (dict(checks=[RESULT | dict(evidence_refs=[])]), 'citation'),
    (dict(checks=[RESULT, RESULT | dict(status='contradicted')]), 'conflict'),
    (dict(checks=[RESULT | dict(status='bad')]), 'integrity'),
    (dict(case=CASE | dict(supplements=[dict(conflicts=['private'],artifact={})])), 'conflict'),
    (dict(payments=PAYMENT | dict(unresolved=1, groups=[{}])), 'unresolved_payments'),
    (dict(claimed_cents=99), 'unsupported_amount'),
    (dict(claimed_cents=True), 'unsupported_amount'),
    (dict(case=CASE | dict(deep_verified=False)), 'deep_review'),
    (dict(case=CASE | dict(deep_verified=True,deep_summary={'identifiers':dict(status='data_defect'),
        'volume':dict(status='explained')}), disposition='no_issue'), 'deep_review'),
])
def test_preflight_rejects_unsupported_decisions(arguments,code):
    result=grade(**arguments)
    assert code in codes(result) and result['blocked']
    assert 'private' not in str(result)
    from fraud_buster.automation.quality import require
    with pytest.raises(IdempotencyConflict):
        require(result)


def test_gaps_are_actionable_and_never_clear_a_no_issue_finding():
    missing=RESULT | dict(status='missing_evidence', evidence_refs=[])
    packet=PACKET | dict(gaps=[dict(kind='ledger',reason='missing')]*3)
    result=grade(checks=[missing,missing],packet=packet,payments=dict(status='unavailable'),
                 links=dict(status='partial'),requests=[dict(status='draft',usable=False)])
    assert {'records','request','unanswered','network','payment_history'} <= codes(result)
    assert result['status']=='attention' and not result['blocked']
    assert len({r['id'] for r in result['checks']})==len(result['checks'])
    assert all(item['action'] and item['owner']=='owner' for item in result['checks'])
    assert grade(checks=[missing], disposition='no_issue')['blocked']
    assert not grade(checks=[],disposition='insufficient_evidence')['blocked']
    assert 'hypotheses' in codes(grade(checks=[]))


def test_changed_findings_remain_auditable_and_pagination_is_bounded():
    first=grade(checks=[RESULT | dict(status='inconclusive')],review_stale=True)
    before=deepcopy(first)
    current=grade(previous=first)
    assert set(current['resolved'])=={i['id'] for i in first['checks']}
    assert not current['checks'] and first==before
    bad=grade(checks=[RESULT | dict(code=str(i),status='missing_evidence') for i in range(130)])
    assert bad['omitted']>0 and len(bad['checks'])<=100
    assert 'integrity' in codes(grade(packet=PACKET | dict(facts=[])))
