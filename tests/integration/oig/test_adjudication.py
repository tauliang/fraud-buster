"""Synthetic protected receipts with private payment roots and independent changes."""
from copy import deepcopy
from datetime import UTC, datetime
import json

import pytest
from psycopg.types.json import Jsonb

from fraud_buster.cases.exports import request_export, download_export
from fraud_buster.cases.export_worker import run_export
from fraud_buster.cases.service import get_case, list_events
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.oig.adjudication import approved, history, receive
from fraud_buster.oig.origin import intake
from independent_fixture import authority_settings
from test_origin import command, EP, OP, RUN, SCOPES

SLOT = '1'*64
SCOPE = SCOPES[0] | dict(dataset='private')
OWNER = OP | dict(data_scopes=SCOPES+[SCOPE])
NOW = datetime(2027,1,1,tzinfo=UTC)
PERIOD = ['2023-01','2023-02']


def _events(*stages):
    events = []
    for seq, (kind, cents) in enumerate([('submitted',0), *stages], 1):
        events.append(dict(event_id=f'e{seq}', previous=None if seq==1 else f'e{seq-1}', sequence=seq,
                           kind=kind, amount_cents=cents, covered_units=int(cents>0 and kind!='reversed'),
                           decided_on='2023-01-27'))
    return events


LINE = dict(line_id='ln_aaaaaaaaaaaa', program='Medicaid', payer='private_plan', site='office',
            biller_key='private_account', patient_key='protected_member', claim_key='private_claim',
            line_key='upstream', service_date='2023-01-25', clinician_key='worker',
            servicing_role='rendering', encounter_key='visit', cross_payer_match=None, code='D0001',
            modifiers=['AB'], units=1, release='included', events=_events(('paid',120)))
OTHER = LINE | dict(line_id='ln_bbbbbbbbbbbb', line_key='second')
ADMIN = dict(role='billing', payee='private_account', service_date='2023-01-15',
             account_valid=False, corrected_account=None, waiver=None, final_release=None,
             documented_service=None)


def prepare(db,tmp_path, *, home=False):
    settings = authority_settings(dict(auth_mode='oidc',oidc_issuer='synthetic',oig_registry={}),
                                  tmp_path/'authority')
    ep = EP | dict(roles=['billing'], unknown_servicer=True, tag='O03') if home else EP
    item = intake(db, OP, episode=ep, **RUN)
    cid = item['case_id']
    case = get_case(db,cid,OP)
    for kind in ('claim','triage','start_review'):
        case = command(db,case,kind,actor=OWNER)
    fields = dict(payer='private_plan', account='private_account', custodian='custodian',
                  authority='purpose', period=PERIOD, slot=SLOT)
    draft = fields | dict(status='draft', questions=['Confirm'], gaps=[], sent=False)
    db.execute('INSERT INTO oig_draft(case_id,slot,body) VALUES(%s,%s,%s)',(cid,SLOT,Jsonb(draft)))
    raw = fields | dict(contract_version=1,case_id=cid,case_version=case['version'],pin=item['pin'],
                        classification='synthetic',sequence=1,supersedes=None,scope=SCOPE,
                        available_at='2024-01-01T00:00:00Z', expires_at='2099-01-01T00:00:00Z',
                        ledger=None, eligibility=None)
    return settings, cid, raw


def offer(settings,raw):
    ref = canonical_id('oig_receipt_v1',raw)
    settings['oig_registry'][ref] = deepcopy(raw)
    return dict(expected_version=raw['case_version'],slot=SLOT,reference=ref)


def ledger(*lines):
    return dict(complete=True, policy_version='v1', lines=list(lines))


@pytest.mark.parametrize(('lines','status','cents'),[
    ([LINE,LINE], 'export_multiplication',120),
    ([LINE | dict(events=_events(('paid',120),('corrected',70)))], 'corrected',70),
    ([LINE | dict(events=_events(('paid',120),('replaced',90),('reversed',90)))], 'reversed',0),
    ([LINE | dict(events=_events(('denied',0)))], 'denied',0),
    ([LINE,OTHER | dict(encounter_key='visit2', service_documented=True),
           ], 'unresolved',240),
    ([LINE | dict(service_documented=True),OTHER | dict(encounter_key='visit2', service_documented=True)],
     'documented_services',240),
    ([LINE,OTHER], 'independent_roots_for_review',240),
    ([LINE,OTHER | dict(site='facility')], 'unresolved',240),
    ([LINE,OTHER | dict(modifiers=['GH'])], 'unresolved',240),
    ([LINE,OTHER | dict(patient_key='another')], 'unresolved',240),
    ([LINE,OTHER | dict(encounter_key=None)], 'unresolved',240),
    ([LINE, LINE | dict(units=2)], 'conflicting_ledger',None),
    ([LINE | dict(events=_events(('paid',120),('paid',130)))], 'conflicting_ledger',None),
    ([], 'missing_ledger',None),
])
def test_dental_root_reconstruction(db, tmp_path, lines, status, cents):
    settings,cid,raw = prepare(db,tmp_path)
    body = offer(settings, raw | dict(ledger=ledger(*lines)))
    assert approved(db,cid,OWNER,settings=settings,now=NOW)[0]['reference']==body['reference']
    result = receive(db,cid,OWNER,body,settings=settings,now=NOW)
    assert result['status']=='accepted'
    assert not approved(db,cid,OWNER,settings=settings,now=NOW)
    summary = history(db,cid,OWNER,settings=settings,now=NOW)
    assert summary['current']['payment']['status']==status
    assert summary['current']['payment']['net_cents']==cents
    assert all(word not in json.dumps(summary) for word in ('private_', 'protected_member','ln_'))
    public = json.dumps(list_events(db,cid,OP))
    assert all(word not in public for word in ('private_', 'protected_member','ln_', 'net_cents', status))


@pytest.mark.parametrize(('changes','status'),[
    ({}, 'status_conflict'),
    (dict(corrected_account='new_account'), 'corrected_account'),
    (dict(final_release='removed'), 'removed_from_final'),
    (dict(final_release='retained'), 'status_conflict'),
    (dict(waiver=dict(role='billing',payee='private_account',start='2023-01-01',end='2023-01-15')), 'waiver_applies'),
    (dict(waiver=dict(role='billing',payee='other',start='2023-01-01',end='2023-01-15')), 'status_conflict'),
    (dict(waiver=dict(role='billing',payee='private_account',start='2023-01-01',end='2023-01-14')), 'status_conflict'),
])
def test_home_care_eligibility_does_not_settle_delivery_or_payment(db,tmp_path,changes,status):
    settings,cid,raw = prepare(db,tmp_path,home=True)
    body = offer(settings,raw|dict(eligibility=ADMIN | changes))
    receive(db,cid,OWNER,body,settings=settings,now=NOW)
    summary = history(db,cid,OWNER,settings=settings,now=NOW)['current']
    assert summary['eligibility']['status']==status
    assert summary['delivery']['status']=='unverified'
    assert summary['payment']['net_cents'] is None


def test_correction_changes_only_dependent_sections_and_never_copies_source(db,tmp_path):
    settings,cid,raw = prepare(db,tmp_path,home=True)
    raw.update(eligibility=ADMIN,ledger=ledger(LINE))
    body = offer(settings,raw)
    first = receive(db,cid,OWNER,body,settings=settings,now=NOW)
    assert first['version']==5 and first['task_id']
    update = raw | dict(case_version=5,sequence=2,supersedes=first['receipt_id'],
                        eligibility=ADMIN | dict(corrected_account='corrected'))
    edit = offer(settings,update)
    revised = receive(db,cid,OWNER,edit,settings=settings,now=NOW)
    assert revised['changed']==['eligibility'] and revised['task_id']!=first['task_id']
    assert receive(db,cid,OWNER,edit,settings=settings,now=NOW)['status']=='already_received'
    assert get_case(db,cid,OWNER)['version']==6
    assert db.execute('select count(*) from review_task where kind=\'reassessment\'').fetchone()==(2,)
    before, after = history(db,cid,OWNER,settings=settings,now=NOW)['items']
    assert after['changes']['eligibility']['before']==before['changes']['eligibility']['after']
    assert after['changes']['eligibility']['after']['status']=='corrected_account'
    assert after['sections']==['eligibility'] and after['questions']==['account']
    with pytest.raises(Forbidden):
        history(db,cid,OP,settings=settings,now=NOW)
    with pytest.raises(IdempotencyConflict):
        command(db,get_case(db,cid,OWNER),'close',settings=settings,actor=OWNER,disposition='no_issue')
    jid = request_export(db,cid,OWNER,6,settings=settings)['job_id']
    assert run_export(db,jid,tmp_path)['state']=='complete'
    content = download_export(db,jid,OWNER,settings=settings)
    assert b'protected_member' not in content and b'net_cents' not in content
    settings['oig_registry'].clear()
    with pytest.raises(Forbidden):
        history(db,cid,OWNER,settings=settings,now=NOW)
    with pytest.raises(Forbidden):
        download_export(db,jid,OWNER,settings=settings)
    with pytest.raises(Forbidden):
        request_export(db,cid,OWNER,6,settings=settings)


@pytest.mark.parametrize('change',[
    dict(classification='historical'), dict(case_id='other'),dict(pin='4'*64),dict(sequence=2),
    dict(available_at='2098-06-01T00:00:00Z'),dict(expires_at='2026-01-01T00:00:00Z'),
    dict(available_at='2020-07-01'),dict(custodian='other'),dict(payer='other'),dict(authority='changed'),
    dict(period=['2022-01','2023-02']),dict(scope=SCOPE|dict(provider_role='other')),
    dict(ledger=ledger(LINE|dict(service_date='2019-12-01'))),
    dict(ledger=ledger(LINE|dict(payer='other'))),dict(ledger=ledger(LINE|dict(code='D9999'))),
    dict(ledger=ledger(LINE|dict(events=_events(('paid',120))[::-1]))),
    dict(eligibility=ADMIN|dict(payee='other')),dict(eligibility=ADMIN|dict(role='servicing')),
    dict(eligibility=None,ledger=None),
])
def test_rejects_mismatched_and_stale_approvals_without_raw_audit(db,tmp_path,change):
    settings,cid,raw = prepare(db,tmp_path,home=True)
    body = offer(settings,raw | dict(ledger=ledger(LINE)) | change)
    with pytest.raises((Forbidden,IdempotencyConflict)):
        receive(db,cid,OWNER,body,settings=settings,now=NOW)
    assert get_case(db,cid,OP)['version']==4
    [reason] = db.execute('select reason from oig_rejection').fetchone()
    assert reason and 'private' not in reason


def test_reloads_private_registry_and_checks_version_actor_and_checksum(db,tmp_path):
    settings,cid,raw = prepare(db,tmp_path)
    body = offer(settings,raw | dict(ledger=ledger(LINE) | dict(complete=False)))
    with pytest.raises(StaleVersion):
        receive(db,cid,OWNER,body|dict(expected_version=3),settings=settings,now=NOW)
    with pytest.raises(Forbidden):
        receive(db,cid,OWNER|dict(sub='r3'),body,settings=settings,now=NOW)
    with pytest.raises(Forbidden):
        receive(db,cid,OP,body,settings=settings,now=NOW)
    registry = tmp_path/'registry.json'
    original = json.dumps(settings.pop('oig_registry'))
    settings['oig_registry_file']=str(registry)
    registry.write_text(original.replace('private_plan','unknown'))
    with pytest.raises(Forbidden):
        receive(db,cid,OWNER,body,settings=settings,now=NOW)
    registry.write_text(original)
    receive(db,cid,OWNER,body,settings=settings,now=NOW)
    assert history(db,cid,OWNER,settings=settings,now=NOW)['current']['payment']['net_cents'] is None
    registry.write_text('invalid')
    with pytest.raises(Forbidden):
        approved(db,cid,OWNER,settings=settings,now=NOW)
    with pytest.raises(Forbidden):
        history(db,cid,OWNER,settings=settings,now=NOW)


def test_receipt_requires_current_registry_for_human_reassessment(db,tmp_path):
    from fraud_buster.automation.reassessment import resolve

    settings,cid,raw = prepare(db,tmp_path)
    body = offer(settings,raw | dict(ledger=ledger(LINE)))
    first = receive(db,cid,OWNER,body,settings=settings,now=NOW)
    update = raw | dict(case_version=5,sequence=2,supersedes=first['receipt_id'],
                        ledger=ledger(LINE),available_at='2023-12-01T00:00:00Z')
    with pytest.raises(IdempotencyConflict):
        receive(db,cid,OWNER,offer(settings,update),settings=settings,now=NOW)
    update['available_at']='2024-06-01T00:00:00Z'
    with pytest.raises(IdempotencyConflict):
        receive(db,cid,OWNER,offer(settings,update),settings=settings,now=NOW)
    review = dict(version=5,reason='Review original service chronology')
    with pytest.raises(Forbidden):
        resolve(db,first['task_id'],OP,review,settings=settings)
    assert resolve(db,first['task_id'],OWNER,review,settings=settings)['status']=='completed'
    settings['oig_registry'].clear()
    with pytest.raises(Forbidden):
        command(db,get_case(db,cid,OWNER),'close',settings=settings,actor=OWNER,disposition='no_issue')


def test_selective_correction_keeps_unrelated_question_open(db,tmp_path):
    settings,cid,raw = prepare(db,tmp_path,home=True)
    initial = raw | dict(eligibility=ADMIN)
    body = offer(settings,initial)
    receive(db,cid,OWNER,body,settings=settings,now=NOW)
    update = initial | dict(case_version=5,sequence=2,supersedes=body['reference'],
                            eligibility=ADMIN | dict(documented_service=True))
    revised = receive(db,cid,OWNER,offer(settings,update),settings=settings,now=NOW)
    assert revised['changed']==['delivery']
    visible = history(db,cid,OWNER,settings=settings,now=NOW)
    assert visible['current']['eligibility']['status']=='status_conflict'
    assert visible['current']['delivery']['status']=='documented'
    assert visible['current']['payment']['net_cents'] is None
