"""Use live case commands and the HTTP boundary against synthetic identities."""
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
import json
from threading import Barrier

import psycopg
import pytest

from fraud_buster.automation.routing import route, inbox, respond
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden, StaleVersion
from independent_fixture import authority_settings
from test_worklist import actor, create, command, patch

NOW = datetime(2026, 7, 1, tzinfo=UTC)


@pytest.fixture
def routed(api_env, tmp_path):
    e = api_env
    settings = authority_settings(e['settings'], tmp_path/'authority.json')
    roster = [dict(**actor(e, sub, ['reviewer']), programs=[e['scope']['program']], capacity=3,
                   available=True, conflicts=[]) for sub in ['r1', 'r2', 'r3']]
    settings['routing_policy'] = dict(enabled=True, revision='v1', supervisor='r3', roster=roster)
    e['app'].state.settings.update(settings)
    return e, settings, roster, actor(e, 'router', ['administrator'])


def token(e, sub):
    return {'Authorization':'Bearer '+e['token'](**actor(e,sub,['reviewer']))}


def test_controlled_assignment_and_handoff(routed):
    e,s,(a,b,sup),admin = routed
    c = create(e, unassigned=True)
    db, case = e['db'], c['case_id']
    assert route(db, case, admin, settings={})['status'] == 'disabled'
    with pytest.raises(Forbidden):
        route(db, case, actor(e), settings=s)
    a['programs'] = []
    result = route(db, case, admin, settings=s, now=NOW)
    assert result['status']=='assigned' and result['owner']=='r2'
    assert route(db, case, admin, settings=s)['status']=='existing'
    url = '/v1/tasks'
    assert e['client'].get(url,headers=token(e,'reviewer')).json()['items']==[]
    view = e['client'].get(url,headers=token(e,'r2'))
    assert view.headers['cache-control']=='no-store'
    [item] = view.json()['items']
    assert item['evidence_refs']==[c['signals'][0]['bundle_id']] and item['version']==2
    assert item['due_at'].startswith('2026-07-03') and item['next_owner']=='r2'
    body = dict(action='accept', version=2, reason='')
    path = url + '/' + item['task_id']
    assert e['client'].post(path,json=body,headers=token(e,'r1')).status_code == 403
    for _ in range(2):
        assert e['client'].post(path,json=body,headers=token(e,'r2')).json()['status']=='accepted'
    assert db.execute('select count(*) from review_task_event').fetchone()[0]==2
    with pytest.raises(Forbidden):
        route(db, case, admin, settings=s, override='reviewer', reason='Move')
    with pytest.raises(ValueError):
        route(db, case, admin, settings=s, override='r1')
    result = route(db, case, admin, settings=s, override='r1', reason='Coverage')
    assert result['owner']=='r1'
    payload = dict(action='decline',version=result['version'],reason='Out of office')
    path = url + '/' + result['task_id']
    assert e['client'].post(path,json=payload,headers=token(e,'r1')).json()['status']=='declined'
    assert not get_case(db,case,admin)['assignee']
    assert route(db,case,admin,settings=s)['owner']=='r2'


def test_eligibility_revocation_scope_conflicts_and_supervisor(routed):
    e,s,(a,b,sup),admin = routed
    c = create(e, unassigned=True)
    db, case = e['db'], c['case_id']
    a['capacity']=1
    create(e,assignee='alias')
    s['routing_policy']['roster'].append(dict(a, sub='alias'))
    b['conflicts']=[case]
    result = route(db,case,admin,settings=s)
    assert result['status']=='exception' and result['owner']=='r3'
    assert result==route(db,case,admin,settings=s)
    [task]=inbox(db,sup,settings=s)
    assert task['kind']=='routing_exception' and 'capacity' in task['reason']
    assert inbox(db,dict(sup,data_scopes=[]),settings=s)==[]
    b['conflicts']=[]
    b['available']=False
    with pytest.raises(Forbidden):
        route(db,case,admin,settings=s,override='r2',reason='Urgent')
    b['available']=True
    result = route(db,case,admin,settings=s)
    assert result['owner']=='r2'
    who = actor(e,'r2',['reviewer'])
    command(e,get_case(db,case,admin),'set_priority',admin,priority='urgent')
    with pytest.raises(StaleVersion):
        respond(db,result['task_id'],who,dict(version=2,action='accept'),settings=s)
    path=s['person_authority'].path
    content=json.loads(path.read_text())
    content['bindings']=[b for b in content['bindings'] if b['sub']!='r2']
    path.write_text(json.dumps(content))
    with pytest.raises(Forbidden):
        respond(db,result['task_id'],who,dict(version=3,action='accept'),settings=s)
    assert route(db,case,admin,settings=s)['status']=='exception'
    assert db.execute('select status from review_task where task_id=%s',(result['task_id'],)).fetchone()[0]=='paused'


def test_capacity_cannot_be_raced(routed):
    e,s,(a,b,sup),admin = routed
    a['capacity']=1
    b['data_scopes']=[]
    cases=[create(e,unassigned=True)['case_id'] for _ in range(2)]
    path=e['db'].execute('SHOW search_path').fetchone()[0]
    barrier=Barrier(2)
    def attempt(case):
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as db:
            db.execute("SELECT set_config('search_path',%s,false)",(path,))
            barrier.wait(timeout=10)
            return route(db,case,admin,settings=s)['status']
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt,cases))==['assigned','exception']


def test_readiness_queue_rechecks_distinct_current_person(routed):
    e,s,(a,b,sup),admin = routed
    c = create(e,assignee='r1')
    patch(e,c,state='in_review',readiness={'submitter':'r1'})
    assert inbox(e['db'],actor(e,'alias',['reviewer']),settings=s)==[]
    assert [t['kind'] for t in inbox(e['db'],b,settings=s)]==['readiness']
    patch(e,c,state='closed')
    assert route(e['db'],c['case_id'],admin,settings=s)['status']=='closed'


def test_verified_capacity_and_private_review_tasks(routed):
    from uuid import uuid4
    from fraud_buster.cases.independent import start_independent_review, submit_independent_review
    e,s,(a,b,sup),admin = routed
    db=e['db']
    c=create(e,assignee='r1')
    for step in ('triage','start_review'):
        c=command(e,c,step,a)
    [proposal]=inbox(db,a,settings=s)
    assert proposal['kind']=='review_selection' and 'r2' in proposal['next_step']
    command_id=str(uuid4())
    def start(accounts):
        return start_independent_review(db,c['case_id'],a,dict(command_id=command_id,
            expected_version=c['version'],reviewers=accounts),settings=s)
    b['capacity']=0
    with pytest.raises(Forbidden):
        start(['r2','r3'])
    b['capacity']=2
    with pytest.raises(Forbidden):
        start(['r1','r3'])
    first=start(['r2','r3'])
    [private]=inbox(db,b,settings=s)
    assert private['kind']=='first_pass' and private['round_id']==first['round_id']
    for who,opinion in [(b,'explained'),(sup,'data_defect')]:
        c=get_case(db,c['case_id'],admin)
        submit_independent_review(db,c['case_id'],first['round_id'],who,dict(command_id=str(uuid4()),
            expected_version=c['version'],outcome=opinion,rationale='Sealed',
            evidence_refs=[c['signals'][0]['bundle_id']]),settings=s)
        assert inbox(db,who,settings=s)==[]
    [item]=inbox(db,a,settings=s)
    assert item['kind']=='adjudication' and 'Sealed' not in str(item)


def test_manual_assignment_and_export_cannot_bypass_policy(routed):
    from uuid import uuid4
    from fraud_buster.cases.commands import apply_command
    from fraud_buster.cases.exports import request_export
    from fraud_buster.automation.routing import policy
    e,s,(a,b,sup),admin = routed
    c=create(e,unassigned=True)
    a['available']=False
    claim=dict(type='claim',reason='Starting review',command_id=str(uuid4()),expected_version=1)
    with pytest.raises(Forbidden):
        apply_command(e['db'],c['case_id'],a,claim,settings=s)
    with pytest.raises(Forbidden):
        request_export(e['db'],c['case_id'],a,1,settings=s)
    with pytest.raises(ValueError):
        policy(dict(routing_policy=s['routing_policy']|dict(supervisor='')))
    with pytest.raises(ValueError):
        policy(dict(routing_policy=s['routing_policy']|dict(handoff_hours=-1)))
