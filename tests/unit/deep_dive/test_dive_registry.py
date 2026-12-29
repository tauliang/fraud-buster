import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from integration.deep_fixtures.registry import reference

from fraud_buster.api.auth import principal
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict
from fraud_buster.deep_dive.registry import (
    approved,
    current_history,
    draft_requests,
    require_scopes,
    update_request,
)


CASE = str(uuid4())
SCOPE = dict(dataset='hcpcs', program='Medicaid', provider_role='billing', cohort='deep-dive-97530')
ACTOR = principal(dict(sub='analyst-7', roles=['analyst'], data_scopes=[SCOPE]))
NOW = datetime(2023, 5, 1, tzinfo=UTC)
BASIS = 'Training agreement 1'
RECORD = reference(CASE, SCOPE, payload={'raw': 'protected-document'})
CORRECTION = RECORD | dict(version='v2', supersedes='v1', source_record='second')
OTHER = RECORD | dict(finding_id='other', source_record='other', outcome='data_defect')


@pytest.fixture
def publish(tmp_path):
    file = tmp_path / 'private.json'

    def write(*records, person=ACTOR, classification='synthetic', now=NOW):
        file.write_text(json.dumps(dict(contract_version=1, records=records)))
        return approved({'deep_dive_file': file}, person, CASE, classification, now)

    return write


def receive(catalog, requests=None, *, question='identifiers', now=NOW):
    return update_request(
        requests or drafts(),
        dict(question_id=question, status='received', access_basis=BASIS, evidence_id=next(iter(catalog))),
        catalog,
        now,
    )


def drafts():
    return draft_requests(ACTOR.sub)


def test_drafts_to_request_blocked_unavailable_and_reopened():
    ids, volume = drafts()
    assert set(r['question_id'] for r in drafts()) == {'identifiers', 'volume'}
    for req in drafts():
        assert req['status'] == 'draft' and req['history'] == []
        assert req['custodian'] is req['payer'] is req['due_date'] is None
        assert req['service_start'] == '2022-06-01' and req['service_end'] == '2023-02-28'
        assert req['program'] == 'Medicaid' and req['records']
    changes = dict(
        question_id='identifiers',
        status='requested',
        custodian='records-team',
        access_basis=BASIS,
        due_date='2023-06-01',
    )
    requested = update_request([ids, volume], changes, {}, NOW)
    assert ids['status'] == 'draft' and requested[1] == volume
    assert requested[0]['status'] == 'requested'
    stalled = dict(
        question_id='identifiers', owner='analyst-b', reason='Access pending', next_step='Check scope'
    )
    blocked = update_request(requested, stalled | dict(status='blocked'), {}, NOW)
    assert blocked[0]['owner'] == 'analyst-b' and blocked[0]['status'] == 'blocked'
    unavailable = update_request(blocked, stalled | dict(status='unavailable'), {}, NOW)
    assert unavailable[0]['reason'] == 'Access pending'
    restarted = update_request(unavailable, changes, {}, NOW)
    assert restarted[0]['status'] == 'requested' and restarted[0]['reason'] is None


@pytest.mark.parametrize(
    'change',
    [
        dict(status='requested', access_basis=BASIS, due_date='2023-06-01'),
        dict(status='requested', custodian='team', due_date='2023-06-01'),
        dict(status='requested', custodian='team', access_basis=BASIS),
        dict(status='draft', due_date='20230201'),
        dict(status='draft', custodian='../secrets'),
        dict(status='draft', payer='guessed'),
        dict(status='draft', actor='analyst-2'),
        dict(status='draft', access_basis='https://private/notes'),
        dict(status='received', evidence_id='file:///etc/secret'),
        dict(status='received', payload={'patient': 'invalid'}),
        dict(status='received'),
        dict(status='resolved', reason='No record'),
        dict(status='blocked', reason='Unavailable'),
        dict(status='unavailable', next_step='Check again', owner='analyst'),
        dict(status='draft', evidence_id='a' * 64),
        dict(status='draft', question_id='unknown'),
    ],
)
def test_incomplete_or_untrusted_changes_are_rejected_without_echo(change):
    with pytest.raises(ValueError) as exc:
        update_request(drafts(), dict(question_id='identifiers') | change, {}, NOW)
    assert all(x not in str(exc.value) for x in ('secret', 'private', 'patient'))


def test_catalog_admission_is_scoped_and_reloads_on_each_use(publish, tmp_path, monkeypatch):
    restricted = SCOPE | dict(dataset='private')
    other = RECORD | dict(scope=restricted)
    assert not publish(other, RECORD | dict(case_id=str(uuid4())), RECORD | dict(classification='historical'))
    assert not publish(RECORD, now=NOW - timedelta(microseconds=1))
    assert not publish(RECORD, classification='historical')
    assert not publish(
        RECORD | dict(classification='historical', scope=SCOPE | dict(cohort='fictional')),
        classification='historical',
    )
    assert not approved({}, ACTOR, CASE, 'synthetic', NOW)
    file = tmp_path / 'private.json'
    monkeypatch.setenv('FRAUD_BUSTER_DEEP_DIVE_FILE', str(file))
    assert publish(RECORD)
    assert approved({}, ACTOR, CASE, 'synthetic', NOW)
    for data in ('{}', '{', '{"contract_version":1,"records":[],"records":[]}', ' ' * (8 * 1024**2 + 1)):
        file.write_text(data)
        assert not approved({}, ACTOR, CASE, 'synthetic', NOW)
    file.unlink()
    assert not approved({}, ACTOR, CASE, 'synthetic', NOW)


@pytest.mark.parametrize(
    'invalid',
    [
        dict(source_record='https://private/notes'),
        dict(source_record='../../private'),
        dict(source_record='C:\\notes'),
        dict(source_record='file:private'),
        dict(payload=dict(source_record='wrong')),
        dict(payload=dict(classification='historical')),
        dict(payload=dict(source_version='wrong')),
        dict(effective_start='20220601'),
        dict(case_id='invalid'),
        dict(question_id='volume'),
        dict(source_type='other'),
        dict(source_type='claims'),
        dict(version='v2', supersedes='v2'),
        dict(effective_start='2021-01-01', effective_end='2022-04-30'),
        dict(effective_start='2022-06-02', effective_end='2022-06-01'),
        dict(available_at='2023-01-31'),
        dict(available_at='invalid'),
        dict(scope=SCOPE | dict(program='another')),
        dict(patient='private'),
    ],
)
def test_bad_catalog_is_unavailable(publish, invalid):
    assert publish(RECORD | invalid) == {}


def test_receipt_rejects_forgery_and_wrong_question_and_rechecks_scope(publish):
    catalog = publish(RECORD)
    change = dict(question_id='identifiers', status='received', access_basis=BASIS)
    with pytest.raises(Forbidden):
        update_request(drafts(), change | dict(evidence_id='f' * 64), catalog, NOW)
    with pytest.raises(Forbidden):
        receive(catalog, question='volume')
    with pytest.raises(ValueError):
        update_request(
            drafts(), change | dict(evidence_id=next(iter(catalog)), access_basis=None), catalog, NOW
        )
    requests = receive(catalog)
    assert require_scopes(ACTOR, requests) is None
    revoked = ACTOR.model_copy(update={'data_scopes': []})
    assert not publish(RECORD, person=revoked)
    with pytest.raises(Forbidden):
        require_scopes(revoked, requests)
    assert 'protected-document' not in json.dumps(requests)
    assert 'protected-document' not in json.dumps(next(iter(catalog.values())).model_dump())
    assert 'protected-document' not in repr(catalog)


def test_repeated_receipts_republication_and_linear_corrections(publish):
    catalog = publish(RECORD)
    state = receive(catalog)
    assert state[0]['status'] == 'received' and state[1] == drafts()[1]
    first = state[0]['history'][0]
    assert first['received_at'] == first['available_at'] == NOW.isoformat()
    assert first['evidence_id'] == next(iter(catalog))
    assert receive(catalog, state, now=NOW + timedelta(days=7)) == state
    assert receive(publish(RECORD | dict(source_record='reprint')), state) == state
    resolved = update_request(
        state,
        dict(question_id='identifiers', status='resolved', reason='Received all requested material'),
        {},
        NOW,
    )
    assert receive(catalog, resolved) == resolved
    revised = receive(publish(CORRECTION), resolved)
    assert revised[0]['status'] == 'received'
    assert revised[0]['history'][0] == first and revised[1] == drafts()[1]
    assert [x['version'] for x in current_history(revised[0])] == ['v2']
    assert receive(catalog, revised) == revised
    for stale in (
        RECORD | dict(payload={'changed': True}),
        CORRECTION | dict(version='v3'),
        CORRECTION | dict(custodian='somebody-else', version='v3', supersedes='v2'),
        OTHER | dict(source_record='second'),
    ):
        with pytest.raises(IdempotencyConflict):
            receive(publish(stale), revised)
    with pytest.raises(IdempotencyConflict):
        receive(publish(CORRECTION))


def test_conflicting_sources_cannot_be_marked_resolved(publish):
    state = receive(publish(RECORD | dict(outcome='explained', payer='payer-a')))
    assert state[0]['payer'] == 'payer-a'
    both = receive(publish(OTHER | dict(payer='payer-b')), state)
    assert both[0]['conflict'] and both[0]['payer'] is None
    assert len(current_history(both[0])) == 2
    with pytest.raises(ValueError):
        update_request(
            both, dict(question_id='identifiers', status='resolved', reason='all received'), {}, NOW
        )
    cleared = receive(publish(OTHER | dict(version='v2', supersedes='v1', outcome='explained')), both)
    assert not cleared[0]['conflict'] and cleared[1] == drafts()[1]


def test_receipts_track_changed_scope_and_require_access_to_every_version(publish):
    restricted = SCOPE | dict(dataset='private')
    extended = principal(dict(sub=ACTOR.sub, roles=['analyst'], data_scopes=[SCOPE, restricted]))
    both = receive(publish(RECORD | dict(scope=restricted), person=extended))
    both = receive(publish(CORRECTION, person=extended), both)
    require_scopes(extended, both)
    with pytest.raises(Forbidden):
        require_scopes(ACTOR, both)


def test_history_detects_corruption(publish):
    from fraud_buster.contracts.errors import IntegrityFailure

    requests = receive(publish(RECORD))
    with pytest.raises(IntegrityFailure):
        require_scopes(ACTOR, [requests[0] | dict(question_id='volume')])
    requests[0]['history'][0]['custodian'] = 'changed'
    with pytest.raises(IntegrityFailure):
        require_scopes(ACTOR, requests)
    del requests[0]['history'][0]['version']
    with pytest.raises(IntegrityFailure):
        require_scopes(ACTOR, requests)


def test_catalog_cannot_be_reused_or_modified_after_admission(publish, monkeypatch):
    catalog = publish(RECORD)
    with pytest.raises(Forbidden):
        receive(catalog, now=NOW - timedelta(seconds=1))
    catalog[next(iter(catalog))].payload.update(changed=True)
    with pytest.raises(Forbidden):
        receive(catalog)
    monkeypatch.setattr('fraud_buster.deep_dive.registry.MAX_RECORDS', 1)
    requests = receive(publish(RECORD))
    with pytest.raises(ValueError, match='limit'):
        receive(publish(OTHER), requests)
    with pytest.raises(ValueError, match='basis'):
        update_request(
            drafts(),
            dict(question_id='identifiers', status='received', evidence_id=next(iter(catalog))),
            publish(RECORD),
            NOW,
        )


def test_reissued_payload_uses_the_new_handle_without_duplicating_the_finding(publish):
    source = RECORD | dict(payload=dict(source_record='handoff', source_version='v1', content='unchanged'))
    requests = receive(publish(source))
    reissue = source | dict(
        source_record='another', payload=source['payload'] | dict(source_record='another')
    )
    assert receive(publish(reissue), requests) == requests
