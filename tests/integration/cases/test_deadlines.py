"""Replay after downtime and both historical cutoff dimensions, in PostgreSQL."""
from datetime import datetime, timedelta, UTC
from uuid import uuid4

from psycopg.types.json import Jsonb
import pytest

from fraud_buster.automation.deadlines import tick
from fraud_buster.automation.routing import route, inbox, respond
from fraud_buster.cases.independent import start_independent_review, submit_independent_review
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden
from test_routing import routed, NOW
from test_worklist import create, patch, command


def run(env, instant):
    e,s,_,admin=env
    return tick(e['db'],admin,settings=s,now=instant)


def test_request_changes_and_internal_delivery(routed):
    e,s,(a,b,sup),admin=routed
    db=e['db']
    c=create(e,assignee='r1')
    c=command(e,c,'create_evidence_request',a,question='Dated unit rules?',records='Schedule',
              owner='r1',due_date='2026-07-02')
    assert run(routed,NOW)['notices']==1
    [task]=inbox(db,a,settings=s)
    assert task['deadline_state']=='upcoming' and task['owner']=='r1'
    assert run(routed,NOW)['duplicates']==1
    assert run(routed,NOW+timedelta(days=1))['due']==1
    assert run(routed,NOW+timedelta(days=2))['overdue']==1
    assert run(routed,NOW+timedelta(days=4))['escalations']==1
    assert run(routed,NOW+timedelta(days=4))['escalations']==0
    [escalation]=inbox(db,sup,settings=s)
    assert escalation['kind']=='escalation'
    assert respond(db,task['task_id'],a,dict(action='acknowledge',version=c['version']),settings=s)
    c=command(e,c,'update_evidence_request',a,request_id=c['evidence_requests'][0]['request_id'],owner='r2')
    assert run(routed,NOW+timedelta(days=5))['notices']==1
    assert not inbox(db,a,settings=s)
    [item]=inbox(db,b,settings=s)
    assert item['owner']=='r2'
    c['evidence_requests'][0]['status']='resolved'
    patch(e,c)
    result=run(routed,NOW+timedelta(days=6))
    assert result['completed']==1 and result['notices']==result['escalations']==0
    assert inbox(db,b,settings=s)[0]['status']=='completed'
    assert all(t['status']=='completed' for t in inbox(db,sup,settings=s))
    assert run(routed,NOW+timedelta(days=10))['notices']==0


def test_blocked_unowned_delivery_failure_and_scope(routed):
    e,s,(a,b,sup),admin=routed
    c=create(e,unassigned=True)
    patch(e,c,evidence_requests=[dict(request_id='one',question='Proof',status='draft',owner='',due_date=None),
                                   dict(request_id='two',question='Source',status='unavailable',owner='r2',due_date=None)])
    assert tick(e['db'],admin,settings={})['monitored']==0
    with pytest.raises(Forbidden):
        tick(e['db'],a,settings=s)
    with pytest.raises(ValueError):
        run(routed,datetime(2026,7,1))
    assert tick(e['db'],dict(admin,data_scopes=[]),settings=s)['monitored']==0
    result=run(routed,NOW)
    assert result['unowned']==result['blocked']==1 and result['monitoring_pct']==100
    assert {i['deadline_state'] for i in inbox(e['db'],sup,settings=s)}=={'unowned'}
    sup['available']=False
    b['available']=False
    failed=run(routed,NOW+timedelta(days=1))
    assert failed['delivery_failures']==2 and failed['monitoring_pct']==0


def test_timeout_is_audited_once_and_assignment_is_recovered(routed):
    e,s,(a,b,sup),admin=routed
    c=create(e,unassigned=True)
    assignment=route(e['db'],c['case_id'],admin,settings=s,now=NOW)
    assert run(routed,NOW+timedelta(hours=47))['escalations']==0
    assert run(routed,NOW+timedelta(hours=73))['escalations']==1
    assert run(routed,NOW+timedelta(hours=74))['escalations']==0
    assert inbox(e['db'],a,settings=s)[0]['status']=='timed_out'
    assert route(e['db'],c['case_id'],admin,settings=s)['owner']!=assignment['owner']


def test_checkpoint_replay_and_late_evidence_cannot_rewrite_the_past(routed):
    e,s,(a,b,sup),admin=routed
    db=e['db']
    c=create(e,assignee='r1')
    for step in ('triage','start_review'):
        c=command(e,c,step,a)
    case=c['case_id']
    rid=start_independent_review(db,case,a,dict(command_id=str(uuid4()),expected_version=c['version'],
                                            reviewers=['r2','r3']),settings=s)['round_id']
    for reviewer in (b,sup):
        submit_independent_review(db,case,rid,reviewer,dict(command_id=str(uuid4()),
            expected_version=get_case(db,case,a)['version'],outcome='explained',rationale='Sealed opinion',
            evidence_refs=[c['signals'][0]['bundle_id']]),settings=s)
    anchor=db.execute('SELECT disclosed_at FROM independent_round WHERE round_id=%s',(rid,)).fetchone()[0].astimezone(UTC)
    def day(n):
        return anchor+timedelta(days=n)
    source=dict(classification='synthetic',case_id=case,round_id=rid,question_id='case',authority='payer',
                finding_id='A:42',source_record='ledger:37',version='1',effective_start='2018-01-01',
                effective_end='2018-12-31',available_at=day(83).isoformat(),scope=a['data_scopes'][0],outcome='explained')
    def admit(item,when):
        db.execute('INSERT INTO followup_evidence(round_id,case_id,finding,evidence_id,received_at,actor) '
                   "VALUES(%s,%s,%s,%s,%s,'r1')",(rid,case,Jsonb(item),item['version']*64,day(when)))
    assert run(routed,day(89))['monitored']==2
    assert run(routed,day(90))['due']==1
    admit(source,91)
    assert run(routed,day(91))['missed']==1
    assert run(routed,day(180))['completed']==1
    admit(source|dict(version='2',supersedes='1',source_record='ledger:38',outcome='unresolved',
                      available_at=day(181).isoformat()),181)
    late=run(routed,day(181))
    assert late['completed']==late['missed']==1
    assert run(routed,day(181))['notices']==0
    records=inbox(db,a,settings=s)
    assert len(records)==2 and 'Sealed opinion' not in str(records)
    assert {t['deadline_state'] for t in records}=={'completed','overdue'}
    assert db.execute("SELECT count(*) FROM review_deadline WHERE missed_at IS NOT NULL").fetchone()[0]==1


def test_new_followup_scope_takes_effect_before_next_sweep_for_both_recipient_and_supervisor(routed):
    e,s,(a,b,sup),admin=routed
    db=e['db']
    c=create(e,assignee='r1')
    for step in ('triage','start_review'):
        c=command(e,c,step,a)
    case=c['case_id']
    rid=start_independent_review(db,case,a,dict(command_id=str(uuid4()),expected_version=c['version'],
                                reviewers=['r2','r3']),settings=s)['round_id']
    for reviewer in (b,sup):
        submit_independent_review(db,case,rid,reviewer,dict(command_id=str(uuid4()),
            expected_version=get_case(db,case,a)['version'],outcome='explained',rationale='Private',
            evidence_refs=[c['signals'][0]['bundle_id']]),settings=s)
    anchor=db.execute('SELECT disclosed_at FROM independent_round WHERE round_id=%s',(rid,)).fetchone()[0]
    run(routed,anchor+timedelta(days=93))
    [escalation]=inbox(db,sup,settings=s)
    checkpoint=inbox(db,a,settings=s)[0]
    assert escalation['kind']=='escalation' and checkpoint['kind']=='checkpoint'
    scope=a['data_scopes'][0] | dict(cohort='restricted')
    finding=dict(classification='synthetic',case_id=case,round_id=rid,question_id='case',authority='payer',
                 finding_id='A:42',source_record='ledger:37',version='1',effective_start='2018-01-01',
                 effective_end='2018-12-31',available_at=anchor.isoformat(),scope=scope,outcome='explained')
    db.execute('INSERT INTO followup_evidence(round_id,case_id,finding,evidence_id,actor) '
               "VALUES(%s,%s,%s,%s,'r1')",(rid,case,Jsonb(finding),'e'*64))
    for person,task in ((sup,escalation),(a,checkpoint)):
        assert inbox(db,person,settings=s)==[]
        answer=dict(version=task['version'],action='acknowledge')
        with pytest.raises(Forbidden):
            respond(db,task['task_id'],person,answer,settings=s)
        # A broader token alone is insufficient until the operator's roster agrees.
        expanded=person | dict(data_scopes=[*person['data_scopes'],scope])
        assert inbox(db,expanded,settings=s)==[]
        person['data_scopes']=expanded['data_scopes']
        assert inbox(db,person,settings=s)
        assert respond(db,task['task_id'],person,answer,settings=s)['status']=='acknowledged'
