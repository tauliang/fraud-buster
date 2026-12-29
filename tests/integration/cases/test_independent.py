"""Synthetic attested-person fixtures exercise protected independent review."""
import json
from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
import pytest
from provider_fixture import provider_input
from test_commands import actor,command
from test_provider_assessments import reviewing
from fraud_buster.cases.independent import start_independent_review,submit_independent_review,resolve_disagreement,independent_review_view,material_basis
from fraud_buster.cases.service import get_case,list_events
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.exports import request_export,download_export
from fraud_buster.cases.export_worker import run_export
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.contracts.errors import Forbidden,IdempotencyConflict,StaleVersion


@pytest.fixture
def trusted(api_env,tmp_path):
    from independent_fixture import authority_settings
    e=api_env;path=tmp_path/'authority.json';settings=authority_settings(e['settings'],path)
    e['app'].state.settings.update(settings)
    return e,settings,path


def current(e,c):return get_case(e['db'],c['case_id'],actor(e))
def start(e,s,c,reviewers=None,**changes):
    return start_independent_review(e['db'],c['case_id'],actor(e),dict(command_id=str(uuid4()),expected_version=c['version'],reviewers=reviewers or ['r1','r2'])|changes,settings=s)
def submit(e,s,c,r,sub,outcome='explained',**changes):
    body=dict(command_id=str(uuid4()),expected_version=current(e,c)['version'],outcome=outcome,rationale='Synthetic private canary FENNEC-9472',evidence_refs=[c['provider_refs'][0]['bundle_id']])|changes
    return submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,sub,['reviewer']),body,settings=s),body



def viewer_round(e, c, sub, role='reviewer'):
    url = f"/v1/cases/{c['case_id']}/independent-reviews"
    response = e['client'].get(url, headers={'Authorization':'Bearer '+e['token'](**actor(e, sub, [role]))})
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    return response.json()['rounds'][0]


def test_first_pass_queue_only_lists_the_current_accounts_own_unfinished_work(trusted, provider_input):
    e, settings, path = trusted
    c = reviewing(e, provider_input)
    r = start(e, settings, c)

    def queue(sub, role='reviewer', status=200, **changes):
        who = actor(e, sub, [role]) | changes
        response = e['client'].get('/v1/cases?view=first-pass',
            headers={'Authorization':'Bearer '+e['token'](**who)})
        assert response.status_code == status
        if status == 200:
            assert response.headers['cache-control'] == 'no-store'
            page = response.json()
            assert page['total'] == len(page['items'])
            for item in page['items']:
                assert set(item)=={'case_id','version','title','state','assignee','priority','disposition'}
            return [item['case_id'] for item in page['items']]

    assert queue('r1') == queue('r2') == [c['case_id']]
    assert queue('r1',data_scopes=[]) == queue('alias') == queue('r3') == []
    queue('r1',role='analyst',status=403)
    queue('unknown',status=403)
    submit(e, settings, c, r, 'r1')
    assert queue('r1') == []
    assert queue('r2') == [c['case_id']]
    entries = json.loads(path.read_text())
    for person in entries['bindings']:
        if person['sub']=='r2':
            person['revision']='2'
    path.write_text(json.dumps(entries))
    assert queue('r2') == []
    new = start(e, settings, current(e,c), reviewers=['r1','r3'])
    assert queue('r2') == []
    assert queue('r1') == queue('r3') == [c['case_id']]
    submit(e, settings, c, new, 'r1')
    submit(e, settings, c, new, 'r3')
    assert queue('r1') == queue('r3') == []


def test_sealed_action_is_account_specific_and_never_exported(trusted, provider_input, monkeypatch):
    import fraud_buster.cases.independent as module
    e, s, _ = trusted
    c = reviewing(e, provider_input)
    r = start(e, s, c)

    def no_opinions(*args):
        raise AssertionError('A sealed review must not read opinion rows')

    with monkeypatch.context() as check:
        check.setattr(module, '_opinions', no_opinions)
        first = viewer_round(e, c, 'r1')
        assert first['viewer_action'] == 'submit'
        assert first == viewer_round(e, c, 'r2')
        neutral = {k:v for k,v in first.items() if k != 'viewer_action'}
        assert not {'participants', 'submissions', 'slot', 'agreement', 'resolutions'} & neutral.keys()
        assert neutral == viewer_round(e, c, 'alias') == viewer_round(e, c, 'r3')
        assert neutral == viewer_round(e, c, 'r1', 'analyst') == viewer_round(e, c, 'unknown')
        who = actor(e, 'r1', ['reviewer'])
        assert 'viewer_action' not in independent_review_view(e['db'], c['case_id'], who, settings=s)['rounds'][0]
        job = request_export(e['db'], c['case_id'], who, current(e, c)['version'], settings=s)
        basis = e['db'].execute('SELECT basis FROM export_job WHERE job_id=%s', (job['job_id'],)).fetchone()[0]
        assert 'viewer_action' not in json.dumps(basis)
    submit(e, s, c, r, 'r1')
    assert viewer_round(e, c, 'r1') == neutral
    assert viewer_round(e, c, 'r3') == neutral
    assert viewer_round(e, c, 'r2') == first
    submit(e, s, c, r, 'r2')
    assert 'viewer_action' not in viewer_round(e, c, 'r3')


def test_only_distinct_third_reviewer_can_act_on_open_disagreement(trusted, provider_input, monkeypatch):
    import fraud_buster.cases.independent as module
    e, s, _ = trusted
    c = reviewing(e, provider_input)
    r = start(e, s, c)
    submit(e, s, c, r, 'r1')
    submit(e, s, c, r, 'r2', outcome='data_defect')
    assert viewer_round(e, c, 'r3')['viewer_action'] == 'adjudicate'
    for sub in ('r1', 'r2', 'alias', 'reviewer', 'unknown'):
        assert 'viewer_action' not in viewer_round(e, c, sub)
    assert 'viewer_action' not in viewer_round(e, c, 'r3', 'analyst')
    who = actor(e, 'r3', ['reviewer'])
    def resolve(status):
        body = dict(command_id=str(uuid4()), expected_version=current(e, c)['version'], status=status,
                    outcome='data_defect', rationale='Synthetic record', evidence_refs=[c['provider_refs'][0]['bundle_id']])
        resolve_disagreement(e['db'], c['case_id'], r['round_id'], who, body, settings=s)
    resolve('unresolved')
    assert viewer_round(e, c, 'r3')['viewer_action'] == 'adjudicate'
    with monkeypatch.context() as capped:
        capped.setattr(module, 'MAX_RESOLUTIONS', 1)
        assert 'viewer_action' not in viewer_round(e, c, 'r3')
        with pytest.raises(IdempotencyConflict):
            resolve('resolved')
    resolve('resolved')
    assert 'viewer_action' not in viewer_round(e, c, 'r3')


def test_pending_concealment_frozen_export_and_latest_second_submit(trusted,provider_input):
    from test_records import execute
    e,s,_=trusted;c=reviewing(e,provider_input)
    c=execute(e,c,'create_evidence_request',question='Synthetic evidence gap',records='Source specification',owner='initial-owner')
    r=start(e,s,c);c=current(e,c);frozen=material_basis(c)
    ack,body=submit(e,s,c,r,'r1');c=current(e,c)
    hidden=independent_review_view(e['db'],c['case_id'],actor(e,'r1',['reviewer']),settings=s)
    job=request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s)
    retry=submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,'r1',['reviewer']),body,settings=s)
    assert retry==ack
    private_hash=e['db'].execute('SELECT body_hash FROM independent_command WHERE case_id=%s AND command_id=%s',(c['case_id'],body['command_id'])).fetchone()[0]
    raw=json.dumps([c,list_events(e['db'],c['case_id'],actor(e)),hidden,ack,e['db'].execute('SELECT basis FROM export_job WHERE job_id=%s',(job['job_id'],)).fetchone()[0]])
    assert 'FENNEC-9472' not in raw and private_hash not in raw
    c=command(e,c,'set_priority',priority='high')
    c=execute(e,c,'update_evidence_request',request_id=c['evidence_requests'][0]['request_id'],owner='new-owner',due_date='2027-01-01')
    assert material_basis(c)==frozen
    submit(e,s,c,r,'r2');view=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)
    assert view['rounds'][0]['qualified'] and len(view['rounds'][0]['submissions'])==2
    assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    assert b'FENNEC-9472' not in download_export(e['db'],job['job_id'],actor(e))
    c=current(e,c);new=request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s)
    assert run_export(e['db'],new['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    packet=download_export(e['db'],new['job_id'],actor(e))
    assert b'FENNEC-9472' in packet and private_hash.encode() not in packet
    assert submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,'r1',['reviewer']),body,settings=s)==ack


def test_alias_missing_identity_stale_and_material_invalidation(trusted,provider_input):
    e,s,_=trusted;c=reviewing(e,provider_input)
    with pytest.raises(Forbidden):start(e,s,c,['r1','alias'])
    with pytest.raises(Forbidden):start(e,s,c,['r1','unknown'])
    r=start(e,s,c);ack,b=submit(e,s,c,r,'r1')
    with pytest.raises(StaleVersion):submit(e,s,c,r,'r2',expected_version=c['version'])
    c=command(e,current(e,c),'add_note',note='Material correction')
    with pytest.raises(IdempotencyConflict):submit(e,s,c,r,'r2')
    assert 'viewer_action' not in viewer_round(e, c, 'r2')
    assert submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,'r1',['reviewer']),b,settings=s)==ack
    assert 'submissions' not in independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]


def test_standalone_readiness_fails_without_attested_independence(api_env,provider_input):
    e=api_env;c=reviewing(e,provider_input)
    with pytest.raises(Forbidden):command(e,c,'request_external_readiness',conclusion='Synthetic readiness')


def readiness(e,s,c,kind,sub='fictional-analyst',**parameters):
    return apply_command(e['db'],c['case_id'],actor(e,sub,['analyst','reviewer']),dict(command_id=str(uuid4()),type=kind,expected_version=c['version'],reason='Synthetic readiness',evidence_refs=[],parameters=parameters),settings=s)


def test_disagreement_third_person_alias_and_append_only_resolution(trusted,provider_input):
    e,s,_=trusted;c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2',outcome='data_defect')
    c=current(e,c);v=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert not v['qualified'] and not v['agreement'] and len(v['submissions'])==2
    b=dict(command_id=str(uuid4()),expected_version=c['version'],status='unresolved',outcome='unresolved',rationale='Synthetic unresolved disagreement',evidence_refs=[c['provider_refs'][0]['bundle_id']])
    def resolve(sub,body):return resolve_disagreement(e['db'],c['case_id'],r['round_id'],actor(e,sub,['reviewer']),body,settings=s)
    with pytest.raises(Forbidden):resolve('alias',b)
    ack=resolve('r3',b);assert resolve('r3',b)==ack
    with pytest.raises(Forbidden):readiness(e,s,current(e,c),'request_external_readiness',conclusion='Blocked disagreement')
    b=b|dict(command_id=str(uuid4()),expected_version=current(e,c)['version'],status='resolved',outcome='data_defect',rationale='Synthetic explicit source defect adjudication')
    resolve('r3',b);view=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert view['qualified'] and len(view['resolutions'])==2 and len(view['submissions'])==2
    with pytest.raises(IdempotencyConflict):resolve('r3',b|dict(command_id=str(uuid4()),expected_version=current(e,c)['version']))
    assert 'attestation_ref' not in json.dumps(view)


def test_readiness_alias_passive_revocation_and_historical_disclosure(trusted,provider_input):
    e,s,path=trusted;c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2');c=current(e,c)
    c=readiness(e,s,c,'request_external_readiness',conclusion='Synthetic qualified review')
    with pytest.raises(Forbidden):readiness(e,s,c,'approve_readiness','alias',basis_hash=c['approval_basis_hash'])
    c=readiness(e,s,c,'approve_readiness','r3',basis_hash=c['approval_basis_hash']);assert c['state']=='ready_for_external_review'
    entries=json.loads(path.read_text());entries['bindings']=[b for b in entries['bindings'] if b['sub']!='r1'];path.write_text(json.dumps(entries))
    view=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert not view['qualified'] and view['stale'] and len(view['submissions'])==2
    with pytest.raises(Forbidden):readiness(e,s,c,'approve_readiness','r3',basis_hash=c['approval_basis_hash'])
    job=request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s)
    assert not e['db'].execute('SELECT basis FROM export_job WHERE job_id=%s',(job['job_id'],)).fetchone()[0]['independent_reviews']['rounds'][0]['qualified']


@pytest.mark.parametrize('change',['expire','revision','alias'])
def test_first_binding_rechecked_before_second_submission(trusted,provider_input,change):
    e,s,path=trusted;c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1');entries=json.loads(path.read_text())
    for b in entries['bindings']:
        if b['sub']=='r1':
            if change=='expire':b['valid_until']=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
            if change=='revision':b['revision']='2'
        if change=='alias' and b['sub']=='r2':b['person_id']='p1'
    path.write_text(json.dumps(entries))
    with pytest.raises(Forbidden):submit(e,s,c,r,'r2')
    assert 'viewer_action' not in viewer_round(e, c, 'r2')
    view=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert 'submissions' not in view and not view['qualified']


def test_two_unresolved_is_never_benign_or_ready(trusted,provider_input):
    e,s,_=trusted;c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1',outcome='unresolved');submit(e,s,c,r,'r2',outcome='unresolved')
    v=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert v['agreement'] and not v['qualified'] and 'evidence_unresolved' in v['block_reasons']
    with pytest.raises(Forbidden):readiness(e,s,current(e,c),'request_external_readiness',conclusion='Insufficient')


def test_private_generic_collision_retry_ownership_and_changed_body(trusted,provider_input):
    e,s,_=trusted;c=reviewing(e,provider_input);r=start(e,s,c);c=current(e,c)
    note=dict(command_id=str(uuid4()),type='add_note',expected_version=c['version'],reason='Generic note',evidence_refs=[],parameters=dict(note='Material correction'))
    c=apply_command(e['db'],c['case_id'],actor(e),note);r=start(e,s,c)
    with pytest.raises(IdempotencyConflict):start(e,s,current(e,c),command_id=note['command_id'])
    with pytest.raises(Forbidden):submit(e,s,c,r,'r1',command_id=note['command_id'])
    ack,b=submit(e,s,c,r,'r1')
    with pytest.raises(IdempotencyConflict):submit(e,s,c,r,'r1',**(b|dict(rationale='Changed private body')))
    with pytest.raises(Forbidden):submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,'r2',['reviewer']),b,settings=s)
    for sub,error in [('r1',IdempotencyConflict),('r2',Forbidden)]:
        with pytest.raises(error):apply_command(e['db'],c['case_id'],actor(e,sub,['reviewer']),note|dict(command_id=b['command_id']),settings=s)
    assert submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,'r1',['reviewer']),b,settings=s)==ack


def test_private_api_bounds_roles_namespace_and_no_store(trusted,provider_input):
    e,s,_=trusted;c=reviewing(e,provider_input);url='/v1/cases/'+c['case_id']+'/independent-reviews'
    headers=lambda sub,**extra:{'Authorization':'Bearer '+e['token'](**(actor(e,sub,['reviewer'])|extra))}
    body=dict(command_id=str(uuid4()),expected_version=c['version'],reviewers=['r1','r2'])
    response=e['client'].post(url,json=body|dict(namespace='attacker'));assert response.status_code==400 and response.headers['cache-control']=='no-store'
    assert e['client'].post(url,content=b'x'*32769).status_code==413
    result=e['client'].post(url,json=body);assert result.status_code==200 and result.headers['cache-control']=='no-store'
    rid=result.json()['round_id'];suburl=url+'/'+rid+'/submissions'
    b=dict(command_id=str(uuid4()),expected_version=current(e,c)['version'],outcome='explained',rationale='API privacy canary',evidence_refs=[c['provider_refs'][0]['bundle_id']])
    assert e['client'].post(suburl,json=b).status_code==403
    response=e['client'].post(suburl,json=b,headers=headers('r1',namespace='attacker',person_id='forged'));assert response.status_code==200
    assert 'API privacy canary' not in response.text and 'API privacy canary' not in e['client'].get(url,headers=headers('r1')).text
    b.update(command_id=str(uuid4()),expected_version=current(e,c)['version'],outcome='data_defect')
    assert e['client'].post(suburl,json=b,headers=headers('r2')).status_code==200
    resolveurl=url+'/'+rid+'/resolutions';b.update(command_id=str(uuid4()),expected_version=current(e,c)['version'],status='resolved',rationale='Synthetic API adjudication')
    assert e['client'].post(resolveurl,json=b,headers=headers('r3')).status_code==200
    assert e['client'].get(url).json()['rounds'][0]['qualified']
    assert e['client'].get(url,headers=headers('r1',data_scopes=[])).status_code==403
    assert e['client'].post(suburl,json={},headers=headers('r1',data_scopes=[])).status_code==400


def test_current_and_frozen_scopes_protect_view_retry_and_download(trusted,provider_input):
    from test_records import execute,upload
    e,s,_=trusted;c=reviewing(e,provider_input);oldscope=actor(e)['data_scopes'][0];restricted=oldscope|dict(cohort='restricted')
    broad=actor(e);broad['data_scopes'].append(restricted)
    # Pin the restricted source before starting, then remove its projection only in
    # a DB-corruption probe: the frozen round must still deny a narrower reader.
    c=execute(e,c,'attach_supplement',broad,**(upload(e)|dict(required_scopes=[restricted])))
    r=start_independent_review(e['db'],c['case_id'],broad,dict(command_id=str(uuid4()),expected_version=c['version'],reviewers=['r1','r2']),settings=s)
    case=current_broad=get_case(e['db'],c['case_id'],broad)
    b=dict(command_id=str(uuid4()),expected_version=case['version'],outcome='explained',rationale='Scoped private canary',evidence_refs=[c['provider_refs'][0]['bundle_id']])
    who=actor(e,'r1',['reviewer']);who['data_scopes'].append(restricted)
    ack=submit_independent_review(e['db'],c['case_id'],r['round_id'],who,b,settings=s)
    for operation in [lambda:independent_review_view(e['db'],c['case_id'],actor(e),settings=s),lambda:submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,'r1',['reviewer']),b,settings=s),lambda:request_export(e['db'],c['case_id'],actor(e),1,settings=s)]:
        with pytest.raises(Forbidden):operation()
    job=request_export(e['db'],c['case_id'],broad,current_broad['version']+1,settings=s)
    assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    # Current projection accidentally loses a restriction: frozen scopes still gate.
    saved=get_case(e['db'],c['case_id'],broad);saved['supplements']=[]
    from psycopg.types.json import Jsonb
    e['db'].execute('UPDATE review_case SET payload=%s WHERE case_id=%s',(Jsonb(saved),c['case_id']))
    with pytest.raises(Forbidden):independent_review_view(e['db'],c['case_id'],actor(e),settings=s)
    with pytest.raises(Forbidden):submit_independent_review(e['db'],c['case_id'],r['round_id'],actor(e,'r1',['reviewer']),b,settings=s)
    with pytest.raises(Forbidden):download_export(e['db'],job['job_id'],actor(e))
    assert submit_independent_review(e['db'],c['case_id'],r['round_id'],who,b,settings=s)==ack


def test_protected_immutability_rollback_and_concurrent_same_slot(trusted,provider_input):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    import psycopg
    e,s,_=trusted;c=reviewing(e,provider_input)
    with pytest.raises(RuntimeError):
        with e['db'].transaction():start(e,s,c);raise RuntimeError('Rollback')
    assert e['db'].execute('SELECT count(*) FROM independent_round').fetchone()==(0,)
    r=start(e,s,c);barrier=Barrier(2);path=e['db'].execute('SHOW search_path').fetchone()[0]
    def writer(_):
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as connection:
            connection.execute('SELECT set_config(\'search_path\',%s,false)',(path,));barrier.wait(timeout=10)
            try:return submit_independent_review(connection,c['case_id'],r['round_id'],actor(e,'r1',['reviewer']),dict(command_id=str(uuid4()),expected_version=c['version']+1,outcome='explained',rationale='Concurrent synthetic',evidence_refs=[c['provider_refs'][0]['bundle_id']]),settings=s)['case_version']
            except StaleVersion:return 'stale'
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(writer,[1,2]))
    assert sorted(map(str,results))==['5','stale']
    for sql in ["UPDATE independent_submission SET opinion='{}'","DELETE FROM independent_submission","UPDATE independent_round SET material='{}'","DELETE FROM independent_round","UPDATE independent_command SET body_hash=repeat('0',64)"]:
        with pytest.raises(psycopg.errors.CheckViolation):e['db'].execute(sql)
    assert e['db'].execute('SELECT count(*) FROM independent_submission').fetchone()==(1,)


def test_private_path_attestation_omitted_and_complete_history_limit(trusted,provider_input,monkeypatch):
    import fraud_buster.cases.independent as module
    e,s,path=trusted;entries=json.loads(path.read_text())
    for b in entries['bindings']:b['attestation_ref']='file:///private/identity/LOCAL-LOCATION-CANARY'
    path.write_text(json.dumps(entries));c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2')
    view=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)
    job=request_export(e['db'],c['case_id'],actor(e),current(e,c)['version'],settings=s)
    assert 'LOCAL-LOCATION-CANARY' not in json.dumps(view) and 'LOCAL-LOCATION-CANARY' not in json.dumps(e['db'].execute('SELECT basis FROM export_job WHERE job_id=%s',(job['job_id'],)).fetchone()[0])
    monkeypatch.setattr(module,'MAX_ROUNDS',1)
    with pytest.raises(IdempotencyConflict):start(e,s,current(e,c))
    monkeypatch.setattr(module,'MAX_ROUNDS',0)
    with pytest.raises(IdempotencyConflict):independent_review_view(e['db'],c['case_id'],actor(e),settings=s)
    with pytest.raises(IdempotencyConflict):request_export(e['db'],c['case_id'],actor(e),current(e,c)['version'],settings=s)


def test_disclosed_historical_public_basis_reconstructs_after_material_edit(trusted,provider_input):
    from fraud_buster.api.catalog import public
    from fraud_buster.cases.independent import material_snapshot
    e,s,_=trusted;c=reviewing(e,provider_input);original=public(material_snapshot(c));r=start(e,s,c)
    submit(e,s,c,r,'r1');submit(e,s,c,r,'r2');c=command(e,current(e,c),'add_note',note='Later material correction outside frozen original')
    v=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert v['stale'] and not v['qualified'] and v['frozen_material']==original
    assert v['public_material_hash_version']==1 and v['public_material_hash']==canonical_id('independent_public_material_v1',v['frozen_material'])
    assert 'file://' not in json.dumps(v) and str(provider_input['artifact_root']) not in json.dumps(v)
    job=request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s)
    assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    packet=json.loads(download_export(e['db'],job['job_id'],actor(e)));frozen=packet['independent_reviews']['rounds'][0]
    assert frozen['frozen_material']==original and frozen['public_material_hash']==canonical_id('independent_public_material_v1',frozen['frozen_material'])
    assert packet['case']['notes'] and frozen['frozen_material']['notes']==[]
    assert 'human_identity_eligible' not in packet['independent_reviews']


def test_view_and_combined_export_budget_preflight_before_opinion_reads(trusted,provider_input,monkeypatch):
    from fraud_buster.cases.limits import Capacity
    import fraud_buster.cases.independent as module
    e,s,_=trusted;c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2');c=current(e,c)
    def forbidden_read(*args):raise AssertionError('Opinion materialized before SQL budget preflight')
    monkeypatch.setattr(module,'_opinions',forbidden_read)
    with pytest.raises(Capacity):independent_review_view(e['db'],c['case_id'],actor(e),settings=s,budget_bytes=100)
    with pytest.raises(Capacity):request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s,budget_bytes=100)
    e['app'].state.settings['independent_review_limit_bytes']=100
    response=e['client'].get('/v1/cases/'+c['case_id']+'/independent-reviews')
    assert response.status_code==429 and 'FENNEC-9472' not in response.text
    assert e['db'].execute('SELECT count(*) FROM export_job').fetchone()==(0,)


def test_start_exact_retry_no_body_nonparticipant_and_submission_rollback(trusted,provider_input):
    import psycopg
    e,s,_=trusted;c=reviewing(e,provider_input);b=dict(command_id=str(uuid4()),expected_version=c['version'],reviewers=['r1','r2'])
    r=start_independent_review(e['db'],c['case_id'],actor(e),b,settings=s)
    assert start_independent_review(e['db'],c['case_id'],actor(e),b,settings=s)==r
    with pytest.raises(IdempotencyConflict):start_independent_review(e['db'],c['case_id'],actor(e),b|dict(reviewers=['r1','r3']),settings=s)
    with pytest.raises(Forbidden):submit(e,s,c,r,'r3')
    with pytest.raises(ValueError):submit(e,s,c,r,'r1',evidence_refs=['a'*64])
    before=current(e,c)
    with pytest.raises(RuntimeError):
        with e['db'].transaction():submit(e,s,c,r,'r1');raise RuntimeError('Atomic rollback')
    assert current(e,c)==before and e['db'].execute('SELECT count(*) FROM independent_submission').fetchone()==(0,)
    with pytest.raises(psycopg.errors.CheckViolation):e['db'].execute('UPDATE independent_round SET disclosed_at=now()')
    url='/v1/cases/'+c['case_id']+'/independent-reviews'
    assert e['client'].post(url).status_code==400
    assert e['client'].post(url+'/'+r['round_id']+'/submissions',headers={'Authorization':'Bearer '+e['token'](**actor(e,'r1',['reviewer']))}).status_code==400


def test_mixed_origin_requires_humans_and_assessment_retires_round(trusted,provider_input):
    from test_commands import reviewing as signal_reviewing
    from fraud_buster.evidence.provider import build_provider_dossier
    from fraud_buster.cases.provider_cases import register_provider_dossier
    from test_provider_assessments import params
    e,s,_=trusted;b=build_provider_dossier(**provider_input)
    register_provider_dossier(e['db'],actor(e),b,dict(artifact_root=provider_input['artifact_root'],provider_source_roots=[provider_input['source']['root']]))
    c=command(e,signal_reviewing(e),'attach_provider',dossier_id=b['dossier_id'])
    with pytest.raises(Forbidden):readiness(e,s,c,'request_external_readiness',conclusion='Distinct accounts alone insufficient')
    r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2');c=current(e,c)
    c=command(e,c,'record_provider_assessment',**params(c))
    v=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert v['stale'] and not v['qualified'] and v['submissions'] and c['independent_review']['status']=='invalidated'


def test_readiness_submitter_revision_and_adjudicator_expiry_fail_live_qualification(trusted,provider_input):
    import psycopg
    e,s,path=trusted;c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2');c=current(e,c)
    c=readiness(e,s,c,'request_external_readiness',conclusion='Synthetic frozen submitter')
    entries=json.loads(path.read_text())
    for b in entries['bindings']:
        if b['sub']=='fictional-analyst':b['revision']='2'
    path.write_text(json.dumps(entries))
    with pytest.raises(Forbidden):readiness(e,s,c,'approve_readiness','r3',basis_hash=c['approval_basis_hash'])
    with pytest.raises(psycopg.errors.CheckViolation):e['db'].execute("UPDATE independent_readiness_binding SET binding='{}'")
    # A fresh round retains old disclosed records and creates a new disagreement.
    r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2',outcome='data_defect');c=current(e,c)
    b=dict(command_id=str(uuid4()),expected_version=c['version'],status='resolved',outcome='data_defect',rationale='Synthetic third-person adjudication',evidence_refs=[c['provider_refs'][0]['bundle_id']])
    resolve_disagreement(e['db'],c['case_id'],r['round_id'],actor(e,'r3',['reviewer']),b,settings=s)
    with pytest.raises(psycopg.errors.CheckViolation):e['db'].execute("UPDATE independent_resolution SET opinion='{}'")
    entries=json.loads(path.read_text())
    for entry in entries['bindings']:
        if entry['sub']=='r3':entry['valid_until']=(datetime.now(timezone.utc)-timedelta(minutes=5)).isoformat()
    path.write_text(json.dumps(entries))
    view=independent_review_view(e['db'],c['case_id'],actor(e),settings=s)['rounds'][0]
    assert not view['qualified'] and 'adjudicator_identity_unqualified' in view['block_reasons'] and view['resolutions']


@pytest.mark.parametrize('via_api',[False,True])
def test_concurrent_restricted_round_cannot_cross_protected_preflight(trusted,provider_input,monkeypatch,via_api):
    """Actual second connection commits the review race, or waits on the view lock."""
    from concurrent.futures import ThreadPoolExecutor
    import psycopg
    import fraud_buster.cases.independent as module
    from test_records import execute,upload
    e,s,_=trusted;c=reviewing(e,provider_input);narrow=actor(e)
    restricted=narrow['data_scopes'][0]|dict(cohort='restricted')
    broad=actor(e);broad['data_scopes'].append(restricted)
    search_path=e['db'].execute('SHOW search_path').fetchone()[0]
    original=module.independent_preflight;writes=[];authorized_round_ids=set()
    def publish():
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as writer:
            writer.execute("SELECT set_config('search_path',%s,false)",(search_path,))
            writer.execute("SET lock_timeout='300ms'")
            try:
                other=e|dict(db=writer)
                changed=execute(other,c,'attach_supplement',broad,**(upload(e)|dict(required_scopes=[restricted],title='RESTRICTED-SCOPE-CANARY')))
                receipt=start_independent_review(writer,c['case_id'],broad,dict(command_id=str(uuid4()),expected_version=changed['version'],reviewers=['r1','r2']),settings=s)
                for sub in ['r1','r2']:
                    changed=get_case(writer,c['case_id'],broad)
                    submit_independent_review(writer,c['case_id'],receipt['round_id'],broad|dict(sub=sub,roles=['reviewer']),dict(command_id=str(uuid4()),expected_version=changed['version'],outcome='explained',rationale='RESTRICTED-OPINION-CANARY',evidence_refs=[changed['provider_refs'][0]['bundle_id']]),settings=s)
                return True
            except psycopg.errors.LockNotAvailable:
                return False
    with ThreadPoolExecutor(max_workers=1) as pool:
        def interleave(connection,case_id,who,**kwargs):
            size=original(connection,case_id,who,**kwargs)
            authorized_round_ids.update(str(row[0]) for row in connection.execute('SELECT round_id FROM independent_round WHERE case_id=%s',(case_id,)).fetchall())
            # Pause exactly after authorization/budget, before materialization.
            writes.append(pool.submit(publish).result(timeout=10))
            return size
        monkeypatch.setattr(module,'independent_preflight',interleave)
        if via_api:
            response=e['client'].get('/v1/cases/'+c['case_id']+'/independent-reviews')
            assert response.status_code==200,response.text
            returned=response.json()
        else:
            returned=module.independent_review_view(e['db'],c['case_id'],narrow,settings=s)
    # A serialized reader finishes first. Commit the identical concurrent work
    # once its lock releases, proving this is a real restricted published round.
    if not writes[0]:assert publish()
    with pytest.raises(Forbidden):get_case(e['db'],c['case_id'],narrow)
    assert {'restricted_material_leaked':'RESTRICTED-SCOPE-CANARY' in json.dumps(returned),'private_opinions_leaked':'RESTRICTED-OPINION-CANARY' in json.dumps(returned)}==dict(restricted_material_leaked=False,private_opinions_leaked=False)
    assert {r['round_id'] for r in returned['rounds']}<=authorized_round_ids
    assert returned['case_version']==c['version']
