"""Synthetic unattended release, human decisions and recovery. No historical records or model."""
import contextlib
from io import StringIO
import json
from uuid import uuid4

import pytest

from fraud_buster.api.request_routes import save
from fraud_buster.automation import metrics, preparation, routing, surveillance, worker
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.independent import start_independent_review, submit_independent_review
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from independent_fixture import authority_settings


def test_unattended_journey(api_env, operator, policy, tmp_path, monkeypatch):
    db=api_env['db']
    authority=tmp_path/'people.json'
    settings=authority_settings(api_env['settings'],authority)
    def reviewer(sub):
        return dict(sub=sub,roles=['reviewer'],data_scopes=operator['data_scopes'])
    owner,second,third=map(reviewer,['fictional-analyst','r2','r3'])
    roster=[dict(person,capacity=3,available=True,conflicts=[],
                 programs=['Medicaid'] if person==owner else []) for person in (owner,second,third)]
    settings.update(policy, person_authority_file=str(authority),
                    routing_policy=dict(enabled=True,revision='fixture-1',supervisor='r3',roster=roster),
                    custodians={key:dict(custodian='Synthetic unit',access_basis='Internal simulation')
                                for key in ('identifiers','volume')})
    def run(**changes):
        return worker.tick(db,operator,settings|changes)
    def count(table):
        return db.execute('SELECT count(*) FROM '+table).fetchone()[0]

    # Loss of the approved source interrupts screening before a case can be opened.
    def unavailable(*args):
        raise OSError('synthetic outage')
    with monkeypatch.context() as patch:
        patch.setattr(surveillance,'_load',unavailable)
        failed=run()
        assert failed['status']=='retry' and failed['reason'] and failed['owner']
        assert run()['status']=='exhausted' and count('review_case')==0
    first=run(resume=True)
    assert first['status']=='complete' and first['event_id']==failed['event_id']
    for _ in range(2):
        replay=run()
        assert replay['event_id']==first['event_id'] and replay['intake']==first['intake']
    assert count('review_case')==count('automation_packet')==count('review_task')==1
    cid=str(db.execute('SELECT case_id FROM review_case').fetchone()[0])
    def case():
        return get_case(db,cid,owner)
    def tasks(person):
        return routing.inbox(db,person,settings=settings)
    def command(action,**params):
        return apply_command(db,cid,owner,dict(type=action,reason='Human exercise step',
            expected_version=case()['version'],command_id=str(uuid4()),parameters=params),settings=settings)

    # Repeat through the installed operator entry point, using the same isolated schema.
    path=tmp_path/'worker.json'
    config={k:settings[k] for k in (*policy,'auth_mode','oidc_issuer','person_authority_file',
                                    'routing_policy','custodians')}
    path.write_text(json.dumps(dict(actor=operator,settings=config)))
    with monkeypatch.context() as patch:
        patch.setenv('FRAUD_BUSTER_WATCH_FILE',str(path))
        patch.setenv('FRAUD_BUSTER_DATABASE_URL','synthetic')
        patch.setattr(worker.psycopg,'connect',lambda *a,**kw:contextlib.nullcontext(db))
        output=StringIO()
        with contextlib.redirect_stdout(output):
            worker.main()
        assert json.loads(output.getvalue())['event_id']==first['event_id']
    packet=preparation.latest(db,cid,owner)
    url='/v1/cases/'+cid+'/automation'
    read=api_env['client'].get(url,headers={'Authorization':'Bearer '+api_env['token'](**owner)})
    assert read.status_code==200 and read.json()['packet']['packet_id']==packet['packet']['packet_id']
    denied=owner|dict(data_scopes=[])
    assert api_env['client'].get(url,headers={'Authorization':'Bearer '+api_env['token'](**denied)}).status_code==403
    assert packet['brief'] and packet['brief']['suggestion'] is None
    preparation.guard_handoff(db,case(),owner)
    assert case()['assignee']==owner['sub'] and len(case()['signals'])>=2
    assert not case().get('evidence_requests')
    assert packet['packet']['facts'] and packet['packet']['gaps']
    assert packet['hypotheses']['checks'] and packet['quality']['checks']
    assert len(packet['requests'])==len({r['request_id'] for r in packet['requests']})>0
    assert all(r['status']=='draft' for r in packet['requests'])
    [handoff]=tasks(owner)
    routing.respond(db,handoff['task_id'],owner,dict(version=case()['version'],action='accept'),settings=settings)
    save(db,cid,owner,settings,packet['requests'][0]['request_id'])
    with pytest.raises(IntegrityFailure):
        preparation.guard_handoff(db,case(),owner)
    [request]=case()['evidence_requests']
    # Deliberately backdate the simulated due date so the test is independent of wall clock.
    command('update_evidence_request',request_id=request['request_id'],due_date='2000-01-01')
    prior=dict(source='mapping',sequence=1,digest='a'*64,source_version='v1',findings=['identifiers'])
    old=run(editions={cid:[prior]})
    assert old['deadlines']['overdue']==old['deadlines']['escalations']==1
    assert len([r for r in tasks(third) if r['kind']=='escalation'])==1
    revised=dict(prior,sequence=2,digest='b'*64,source_version='v2')
    run(editions={cid:[revised]})
    version=case()['version']
    assert run(editions={cid:[revised,prior]})['deadlines']['escalations']==0
    assert version==case()['version'] and count('review_edition')==2
    [task]=[row for row in tasks(owner) if row['kind']=='reassessment']
    assert 'identifiers' in task['dependency'] and 'volume' not in task['dependency']
    assert sum(row['kind']=='request' for row in tasks(owner))==1
    assert len(case()['evidence_requests'])==1 and case()['evidence_requests'][0]['status']=='draft'

    command('triage')
    command('start_review')
    review=start_independent_review(db,cid,owner,dict(expected_version=case()['version'],
        command_id=str(uuid4()),reviewers=['r2','r3']),settings=settings)
    for actor,conclusion in [(second,'explained'),(third,'data_defect')]:
        visible=tasks(actor)
        assert any(t['kind']=='first_pass' for t in visible) and 'Private exercise note' not in str(visible)
        submit_independent_review(db,cid,review['round_id'],actor,dict(command_id=str(uuid4()),
            expected_version=case()['version'],outcome=conclusion,rationale='Private exercise note',
            evidence_refs=[case()['signals'][0]['bundle_id']]),settings=settings)
    assert any(t['kind']=='adjudication' for t in tasks(owner))
    report=metrics.fetch(db,operator,settings)
    assert report['work']['overdue']==1 and report['work']['open']==1
    assert cid not in str(metrics.fetch(db,operator,settings,leadership=True))
    assert not metrics.fetch(db,operator|dict(data_scopes=[]),settings)['tasks']

    directory=json.loads(authority.read_text())
    directory['bindings']=[b for b in directory['bindings'] if b['sub']!='r2']
    authority.write_text(json.dumps(directory))
    with pytest.raises(Forbidden):
        tasks(second)
    run()
    assert not any(t['kind']=='adjudication' for t in tasks(owner))
    with monkeypatch.context() as patch:
        patch.setattr(surveillance,'evaluate_growth',lambda *a:{})
        blocked=run(revision='bad-check',replay=True)
        assert blocked['status']=='blocked' and blocked['reason']
    assert count('review_case')==1 and count('independent_submission')==2
    assert count('independent_resolution')==count('review_approval')==0
    assert case()['disposition'] is None and case()['state']=='in_review'
    assert case()['evidence_requests'][0]['status']=='draft'
    assert db.execute('SELECT count(DISTINCT version) FROM automation_packet').fetchone()[0]>=3
    receipt=dict(classification='synthetic',screening=first['counts'],grouped=first['intake'],
                 cases=1,source_failures=2,replays=3,facts=len(packet['packet']['facts']),
                 hypotheses=packet['hypotheses']['metrics'],quality=packet['quality']['metrics'],
                 drafts=len(packet['requests']),tracked_requests=1,overdue=old['deadlines']['overdue'],
                 escalations=old['deadlines']['escalations'],opinions=count('independent_submission'),
                 approvals=count('review_approval'),packet_versions=count('automation_packet'))
    print('SYNTHETIC_JOURNEY',json.dumps(receipt,sort_keys=True))
