import json

from deep_fixtures.client import auth, read, post, receive
from deep_fixtures.sampled import sampled
from deep_fixtures.votes import agree, start, opinion
from deep_fixtures.handoffs import handoff_payload
from fraud_buster.automation.reassessment import observe


def test_native_correction_does_not_retire_independent_volume(dive):
    sampled(dive,dict(source_type='handoff',payload=handoff_payload()),
            dict(source_type='handoff',version='v2',supersedes='v1',payload=handoff_payload(True)))
    receive(dive,'handoff')
    agreed=agree(dive)
    rid=agreed['rounds'][0]['round_id']
    def decide(question,outcome,**extra):
        citation=read(dive)['choices'][question][-1]['value']
        return post(dive,'review_decision',dict(question_id=question,outcome=outcome,citation=citation,
                    rationale='Authorized finding',contrary='Evidence limitations',**extra))
    decide('identifiers','reporting_defect')
    previous=decide('volume','billing_error',review_round_ids=[rid])
    now=receive(dive,'handoff','v2')
    assert now['reviews']['decisions']=={'volume':previous['reviews']['decisions']['volume']}
    assert now['reviews']['totals']['verified_difference_cents']==2000
    tasks=dive['client'].get('/v1/tasks').json()['items']
    task=next(t for t in tasks if t['kind']=='reassessment')
    assert 'identifiers' in task['dependency'] and 'volume' not in task['dependency']
    url='/v1/tasks/'+task['task_id']+'/reassess'
    reason='Checked the approved replacement'
    assert dive['client'].post(url,json=dict(version=now['version'],reason=reason)).status_code==409
    done=decide('identifiers','reporting_defect')
    result=dive['client'].post(url,json=dict(version=done['version'],reason=reason))
    assert result.status_code==200 and result.json()['status']=='completed'


def test_revoked_authority_queues_one_fresh_round_without_exposing_first_pass(dive):
    sampled(dive)
    old=start(dive)
    post(dive,'review_vote',opinion(old),headers=auth(dive,'r2'))
    settings=dive['app'].state.settings
    path=settings['person_authority'].path
    directory=json.loads(path.read_text())
    next(b for b in directory['bindings'] if b['sub']=='r3')['revision']='2'
    path.write_text(json.dumps(directory))
    result=observe(dive['db'],dive['id'],dive['actor'],[],settings=settings)
    assert result['affected']==['volume'] and len(result['tasks'])==1
    assert observe(dive['db'],dive['id'],dive['actor'],[],settings=settings)['tasks']==[]
    tasks=dive['client'].get('/v1/tasks').json()['items']
    assert 'Checked against payer' not in str(tasks)
    assert old['round_id'] in tasks[0]['dependency']
    assert read(dive)['reviews']['rounds'][0]['can_restart']
