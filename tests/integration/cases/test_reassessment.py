"""Only an authorized human can resolve a material evidence change."""
from uuid import uuid4

import pytest

from fraud_buster.automation.reassessment import observe, resolve
from fraud_buster.automation.routing import inbox
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import IdempotencyConflict, Forbidden, StaleVersion
from test_routing import routed, NOW
from test_worklist import create, patch

FIRST=dict(source='handoff',digest='a'*64,sequence=1,findings=['identifiers'],source_version='v1')
SECOND=dict(FIRST,digest='b'*64,sequence=2,source_version='v2')
CLAIMS=dict(source='claims',digest='c'*64,sequence=1,findings=['volume'],claim_roots=['claim-A'])


def test_out_of_order_replay_correction_and_verified_resolution(routed):
    e,s,(a,b,sup),admin=routed
    db=e['db']
    c=create(e,assignee='r1')
    cid=c['case_id']
    patch(e,c,state='ready_for_external_review',readiness=dict(submitter='r1'))
    def send(*items):
        return observe(db,cid,admin,list(items),settings=s,now=NOW)
    assert send(FIRST,CLAIMS)['status']=='updated'
    assert send(FIRST)['status']=='unchanged'
    with pytest.raises(IdempotencyConflict):
        send(dict(FIRST,digest='f'*64))
    with pytest.raises(Forbidden):
        observe(db,cid,b,[],settings=s)
    changed=send(SECOND)
    assert changed['affected']==['identifiers'] and changed['status']=='reassess'
    assert send(FIRST,SECOND)['status']=='unchanged'
    found=get_case(db,cid,a)
    assert found['version']==2 and found['state']=='in_review' and found['readiness'] is None
    [task]=[t for t in inbox(db,a,settings=s) if t['kind']=='reassessment']
    assert task['task_id']==changed['tasks'][0] and 'v1' in task['change'] and 'v2' in task['change']
    assert 'identifiers' in task['dependency'] and 'volume' not in task['dependency']
    with pytest.raises(IdempotencyConflict):
        apply_command(db,cid,a,dict(type='request_external_readiness',command_id=str(uuid4()),reason='Submit',
            expected_version=2,evidence_refs=[c['signals'][0]['bundle_id']],parameters=dict(conclusion='Check')))
    response=dict(reason='Validated current source and reviewed changes',version=2)
    with pytest.raises(Forbidden):
        resolve(db,task['task_id'],b,response,settings=s)
    with pytest.raises(StaleVersion):
        resolve(db,task['task_id'],a,response|dict(version=1),settings=s)
    assert resolve(db,task['task_id'],a,response,settings=s)['status']=='completed'
    assert send(dict(SECOND,sequence=3))['status']=='updated'
    assert send(dict(SECOND,sequence=4,rule_version='v2'))['affected']==['identifiers']
    assert send(dict(CLAIMS,sequence=2,status='withdrawn'))['affected']==['volume']
    assert db.execute("SELECT count(*) FROM review_task WHERE kind='reassessment'").fetchone()[0]==3
    assert db.execute("SELECT count(*) FROM review_edition WHERE source='handoff'").fetchone()[0]==4


def test_reopen_requires_owner_decision_and_legacy_recheck(routed):
    e,s,(a,b,sup),admin=routed
    db=e['db']
    c=create(e,assignee='r1')
    patch(e,c,state='closed',disposition='no_issue')
    orphan=dict(source='old',sequence=1,digest='e'*64)
    assert observe(db,c['case_id'],admin,[orphan],settings=s)['status']=='updated'
    changed=observe(db,c['case_id'],admin,[orphan|dict(sequence=2,status='withdrawn')],settings=s)
    assert changed['affected']==['legacy'] and changed['version']==1
    [task]=inbox(db,a,settings=s)
    assert task['kind']=='proposed_reopening'
    assert get_case(db,c['case_id'],admin)['disposition']=='no_issue'
    with pytest.raises(IdempotencyConflict):
        resolve(db,task['task_id'],a,dict(reason='Check',version=1),settings=s)
    with pytest.raises(ValueError):
        observe(db,c['case_id'],admin,[dict(FIRST,digest='wrong')],settings=s)


def test_assignment_transfers_one_pending_reassessment_with_an_audit_trail(routed):
    from fraud_buster.automation.routing import route
    e,s,(a,b,sup),admin=routed
    db=e['db']
    case=create(e,assignee='r1')['case_id']
    result=observe(db,case,admin,[FIRST,SECOND],settings=s)
    [task]=result['tasks']
    assert inbox(db,a,settings=s)[0]['task_id']==task
    moved=route(db,case,admin,settings=s,override='r2',reason='Shift coverage')
    assert not inbox(db,a,settings=s)
    [current]=[t for t in inbox(db,b,settings=s) if t['kind']=='reassessment']
    assert current['task_id']==task and current['owner']=='r2' and current['status']=='pending'
    assert not observe(db,case,admin,[SECOND],settings=s)['tasks']
    answer=dict(version=moved['version'],reason='Validated the corrected edition')
    with pytest.raises(Forbidden):
        resolve(db,task,a,answer,settings=s)
    assert resolve(db,task,b,answer,settings=s)['status']=='completed'
    actions=db.execute('SELECT action FROM review_task_event WHERE task_id=%s ORDER BY sequence',(task,)).fetchall()
    assert actions==[('created',),('reassigned',),('completed',)]
