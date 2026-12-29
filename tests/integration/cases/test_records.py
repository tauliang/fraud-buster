"""Requests track investigation work; byte integrity never qualifies a fact."""
import base64
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import pytest
from fraud_buster.cases.commands import apply_command, basis
from fraud_buster.cases.service import get_case, list_events
from fraud_buster.cases.worklist import list_cases, related_cases
from fraud_buster.cases.exports import request_export, download_export
from fraud_buster.cases.export_worker import run_export
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure, StaleVersion
from fraud_buster.features.monthly import artifact_path
from test_commands import actor, new_case, ready


def execute(e,c,kind,who=None,**parameters):
    return apply_command(e['db'],c['case_id'],who or actor(e),dict(command_id=str(uuid4()),type=kind,expected_version=c['version'],reason='Explain investigation work',evidence_refs=[],parameters=parameters),settings=e['settings'])


def upload(e,content=b'Source response',**changes):
    return dict(publisher=None,retrieved_at='2026-12-11',applicability_scope=dict(npi=None,provider_role=None,program=None,state=None,service=None,observation_start=None,observation_end=None),conflicts=[],filename='response.txt',media_type='text/plain',title='Source response',source_url='https://example.org/source',observed_at='2023-05-01',known_at='2026-12-11',effective_start='2022-11-01',effective_end='2023-05-31',applicability='Later national context; payer state and adjudication unknown',required_scopes=actor(e)['data_scopes'],expected_sha256=hashlib.sha256(content).hexdigest(),content_base64=base64.b64encode(content).decode(),**changes)


def request(e,c):
    return execute(e,c,'create_evidence_request',question='Which payer adjudicated these records?',records='Original adjudication records',owner='records-team',due_date='2027-01-02')


def test_request_flow_received_does_not_resolve_and_never_sends(api_env,monkeypatch):
    import socket
    e=api_env;c=request(e,new_case(e));r=c['evidence_requests'][0]
    assert r['status']=='draft' and r['response_ids']==[] and r['created_at']
    # No external network side effect is available while drafts/requests mutate.
    monkeypatch.setattr(socket,'create_connection',lambda *a,**k:pytest.fail('Outreach attempted'))
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],status='requested')
    c=execute(e,c,'attach_supplement',**upload(e));s=c['supplements'][0]
    assert s['qualification']=='provisional' and c['evidence_requests'][0]['status']=='requested'
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],status='received',response_ids=[s['supplement_id']])
    assert c['evidence_requests'][0]['status']=='received'
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],status='resolved',outcome_reason='Records answer only the recorded question')
    assert c['evidence_requests'][0]['status']=='resolved'
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],status='requested',outcome_reason='Reopened because a source correction arrived')
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],status='unavailable',outcome_reason='Source cannot locate records')
    assert c['evidence_requests'][0]['status']=='unavailable'
    assert c['evidence_requests'][0]['outcome_reason']=='Source cannot locate records'
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],status='requested')
    assert list_events(e['db'],c['case_id'],actor(e))[-1]['parameters']['status']=='requested'


@pytest.mark.parametrize('change',[dict(status='received'),dict(status='resolved',outcome_reason='No response'),dict(status='unavailable'),dict(owner=' '),dict(due_date='2027-02-30'),dict(request_id=str(uuid4()))])
def test_invalid_request_update_is_atomic(api_env,change):
    e=api_env;c=request(e,new_case(e));params=dict(request_id=c['evidence_requests'][0]['request_id'])|change
    with pytest.raises(ValueError):execute(e,c,'update_evidence_request',**params)
    assert get_case(e['db'],c['case_id'],actor(e))==c
    assert len(list_events(e['db'],c['case_id'],actor(e)))==c['version']


@pytest.mark.parametrize('change',[dict(filename='../x'),dict(filename='a\r\nx'),dict(source_url='file:///etc/passwd'),dict(root='/tmp'),dict(uri='file:///tmp/x'),dict(qualified=True),dict(independent_corroboration=True),dict(actor='spoof'),dict(observed_at='bad'),dict(effective_end='2022-10-01'),dict(title=' '),dict(content_base64='!'),dict(expected_sha256='0'*64),dict(required_scopes=[])])
def test_attachment_admission_rejects_before_write(api_env,change):
    e=api_env;c=new_case(e);params=upload(e);params.update(change)
    with pytest.raises((ValueError,Forbidden)):execute(e,c,'attach_supplement',**params)
    assert get_case(e['db'],c['case_id'],actor(e))==c


def test_scope_admission_download_worklist_and_export_authorization(api_env):
    e=api_env;c=new_case(e);extra=dict(actor(e)['data_scopes'][0],program='Medicare');params=upload(e);params['required_scopes'].append(extra)
    with pytest.raises(Forbidden):execute(e,c,'attach_supplement',**params)
    who=actor(e);who['data_scopes'].append(extra)
    c=execute(e,c,'attach_supplement',who,**params)
    with pytest.raises(Forbidden):get_case(e['db'],c['case_id'],actor(e))
    with pytest.raises(Forbidden):request_export(e['db'],c['case_id'],actor(e),c['version'])
    page=list_cases(e['db'],actor(e),{},None,50,secret=b'1'*32)
    assert page['total']==0 and page['items']==[]
    page=related_cases(e['db'],actor(e),dict(signal_id=c['signals'][0]['signal_id']),None,50,secret=b'1'*32)
    assert page['total']==0
    headers={'Authorization':'Bearer '+e['token'](**who)}
    url='/v1/cases/'+c['case_id']+'/supplements/'+c['supplements'][0]['supplement_id']+'/download'
    assert e['client'].get(url).status_code==403
    assert e['client'].get(url,headers=headers).status_code==200


def test_material_and_administrative_changes_and_legacy_hash(api_env):
    from fraud_buster.contracts.identity import canonical_id
    e=api_env;c=ready(e)
    assert basis(c,'Same',[])==canonical_id('case_readiness',dict(signals=c['signals'],material_assertions=c['notes'],requested_conclusion='Same',evidence_refs=[]))
    c=request(e,c);assert c['readiness'] is None and c['state']=='in_review'
    r=c['evidence_requests'][0];before=basis(c,'Same',[])
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],owner='another-team',due_date='2027-02-01')
    assert basis(c,'Same',[])==before
    c=execute(e,c,'update_evidence_request',request_id=r['request_id'],question='Corrected question')
    assert basis(c,'Same',[])!=before


def test_wrong_case_missing_and_corrupt_response_rejected(api_env):
    e=api_env;c=request(e,new_case(e));rid=c['evidence_requests'][0]['request_id'];c=execute(e,c,'update_evidence_request',request_id=rid,status='requested')
    other=execute(e,new_case(e),'attach_supplement',**upload(e));sid=other['supplements'][0]['supplement_id']
    for identity in [sid,'0'*64]:
        with pytest.raises(ValueError):execute(e,c,'update_evidence_request',request_id=rid,status='received',response_ids=[identity])
    c=execute(e,c,'attach_supplement',**upload(e));item=c['supplements'][0];path=artifact_path(item['artifact']);old=path.read_bytes()
    try:
        path.chmod(0o644);path.write_bytes(b'Tampered')
        with pytest.raises(IntegrityFailure):execute(e,c,'update_evidence_request',request_id=rid,status='received',response_ids=[item['supplement_id']])
    finally:path.write_bytes(old);path.chmod(0o444)


def test_export_pins_supplements_and_rejects_corruption(api_env):
    e=api_env;c=execute(e,new_case(e),'attach_supplement',**upload(e));job=request_export(e['db'],c['case_id'],actor(e),c['version'])
    execute(e,c,'add_note',note='Later edit')
    assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    data=json.loads(download_export(e['db'],job['job_id'],actor(e)));assert data['case']['supplements'][0]['qualification']=='provisional'
    item=c['supplements'][0];path=artifact_path(item['artifact']);old=path.read_bytes()
    try:
        path.chmod(0o644);path.write_bytes(b'Tampered')
        with pytest.raises(IntegrityFailure):download_export(e['db'],job['job_id'],actor(e))
    finally:path.write_bytes(old);path.chmod(0o444)


def test_api_draft_and_bounded_upload_download(api_env):
    e=api_env;client=e['client'];c=new_case(e)
    body=dict(command_id='draft',type='create_evidence_request',expected_version=1,reason='Track source gap',parameters=dict(question='Who paid?',records='Adjudication',owner='records-team'),evidence_refs=[])
    response=client.post('/v1/cases/'+c['case_id']+'/events',json=body)
    assert response.status_code==200
    c=response.json();assert c['evidence_requests'][0]['status']=='draft'
    body=dict(command_id='upload',expected_version=c['version'],reason='Record supplied context',parameters=upload(e,b'<script>alert(1)</script>'))
    response=client.post('/v1/cases/'+c['case_id']+'/supplements',json=body)
    assert response.status_code==201
    c=response.json();s=c['supplements'][0];url='/v1/cases/'+c['case_id']+'/supplements/'+s['supplement_id']+'/download'
    response=client.get(url);assert response.content==b'<script>alert(1)</script>'
    assert response.headers['content-disposition'].startswith('attachment;') and response.headers['x-content-type-options']=='nosniff'
    assert 'file://' not in json.dumps(c) and 'content_base64' not in json.dumps(c)
    # Actual stream cap applies even without a declared Content-Length.
    e['settings']['supplement_max_bytes']=4
    oversized=client.post('/v1/cases/'+c['case_id']+'/supplements',content=(b'x'*1024 for _ in range(100)))
    assert oversized.status_code==413
    assert get_case(e['db'],c['case_id'],actor(e))['version']==c['version']
    bypass=client.post('/v1/cases/'+c['case_id']+'/events',json=dict(body,type='attach_supplement'))
    assert bypass.status_code==400


def test_supplement_preserves_typed_identity_and_unknowns(api_env):
    e=api_env;c=new_case(e);params=upload(e)
    params.update(publisher='State source',retrieved_at='2026-12-11',applicability_scope=dict(npi='1851726731',provider_role='provider',program='Medicaid',state='NY',service=None,observation_start='2022-11-01',observation_end='2023-05-31'),conflicts=['Payer state is not available in the national activity source'])
    c=execute(e,c,'attach_supplement',**params);s=c['supplements'][0]
    assert s['publisher']=='State source' and s['retrieved_at']=='2026-12-11'
    assert s['applicability_scope']['service'] is None and s['applicability_scope']['state']=='NY'
    assert s['conflicts']==params['conflicts'] and s['qualification']=='provisional'


def test_unknown_observation_and_first_known_dates_remain_unknown(api_env):
    e=api_env;params=upload(e);params.update(observed_at=None,known_at=None)
    c=execute(e,new_case(e),'attach_supplement',**params)
    assert c['supplements'][0]['observed_at'] is None and c['supplements'][0]['known_at'] is None


@pytest.mark.parametrize('change',[dict(owner=None),dict(question=None),dict(response_ids=['bad']),dict(response_ids=['a'*64,'a'*64]),dict(due_date='20270101'),dict(request_id='A'*32)])
def test_request_strict_fields_and_noop_reject_without_event(api_env,change):
    e=api_env;c=request(e,new_case(e));params=dict(request_id=c['evidence_requests'][0]['request_id'])|change
    with pytest.raises(ValueError):execute(e,c,'update_evidence_request',**params)
    with pytest.raises(ValueError):execute(e,c,'update_evidence_request',request_id=c['evidence_requests'][0]['request_id'])
    assert get_case(e['db'],c['case_id'],actor(e))['version']==c['version']


@pytest.mark.parametrize('change',[dict(conflicts=[' ']),dict(source_url=None),dict(observed_at='20261211'),dict(applicability_scope=dict(npi=None,provider_role=None,program=None,state=None,service=None,observation_start='2023-05-01',observation_end='2022-01-01')),dict(applicability_scope=dict(npi=None,provider_role=None,program=None,state=None,service=None,observation_start='20231201',observation_end=None))])
def test_metadata_dates_conflicts_and_optional_url(api_env,change):
    e=api_env;c=new_case(e);params=upload(e);params.update(change)
    if change==dict(source_url=None):assert execute(e,c,'attach_supplement',**params)['supplements'][0]['source_url'] is None
    else:
        with pytest.raises(ValueError):execute(e,c,'attach_supplement',**params)
        assert get_case(e['db'],c['case_id'],actor(e))['version']==1


def test_byte_ceiling_trusted_storage_and_duplicate_admission(api_env):
    from fraud_buster.cases.records import supplement_limit
    from fraud_buster.contracts.errors import IdempotencyConflict
    e=api_env;c=new_case(e)
    for value in [True,0,10*1024**2+1]:
        with pytest.raises(ValueError):supplement_limit(dict(supplement_max_bytes=value))
    e['settings']['supplement_max_bytes']=4
    for content in [b'12345',b'1234567']:
        with pytest.raises(ValueError):execute(e,c,'attach_supplement',**upload(e,content))
    e['settings'].pop('supplement_max_bytes')
    params=upload(e);params['required_scopes']*=2
    with pytest.raises(ValueError):execute(e,c,'attach_supplement',**params)
    body=dict(command_id='upload-retry',type='attach_supplement',expected_version=1,reason='Pin original bytes',evidence_refs=[],parameters=upload(e))
    with pytest.raises(ValueError):apply_command(e['db'],c['case_id'],actor(e),body)
    c=apply_command(e['db'],c['case_id'],actor(e),body,settings=e['settings'])
    assert apply_command(e['db'],c['case_id'],actor(e),body,settings=e['settings'])==c
    with pytest.raises(IdempotencyConflict):apply_command(e['db'],c['case_id'],actor(e),body|dict(reason='Changed reason'),settings=e['settings'])
    with pytest.raises(IdempotencyConflict):execute(e,c,'attach_supplement',**upload(e))
    events=list_events(e['db'],c['case_id'],actor(e));assert 'content_base64' not in json.dumps(events)
    assert upload(e)['content_base64'] not in json.dumps(events)
    assert e['db'].execute('SELECT count(*) FROM review_event WHERE case_id=%s',(c['case_id'],)).fetchone()[0]==2


@pytest.mark.parametrize('mutation',['metadata','qualification','oversized','missing','same-size','uri'])
def test_pinned_metadata_and_binary_tamper_fail_explicitly(api_env,mutation):
    from fraud_buster.cases.records import supplement_bytes
    e=api_env;c=execute(e,new_case(e),'attach_supplement',**upload(e));item=deepcopy(c['supplements'][0]);path=artifact_path(item['artifact']);original=path.read_bytes()
    try:
        if mutation=='metadata':item['title']='Changed title'
        elif mutation=='qualification':item['qualification']='qualified'
        elif mutation=='oversized':item['artifact']['bytes']=10*1024**2+1
        elif mutation=='uri':
            from fraud_buster.contracts.identity import canonical_id
            item['artifact']['uri']='file:///etc/passwd';item['supplement_id']=canonical_id('case_supplement',{k:v for k,v in item.items() if k!='supplement_id'})
        elif mutation=='missing':path.unlink()
        else:path.chmod(0o644);path.write_bytes(b'X'*len(original))
        with pytest.raises(IntegrityFailure):supplement_bytes(item)
    finally:
        if path.exists():path.chmod(0o644)
        path.write_bytes(original);path.chmod(0o444)


@pytest.mark.parametrize('supplements',[None,{},[{}],[dict(required_scopes=[])],[dict(required_scopes=[{}])],[dict(required_scopes=[dict(dataset='hcpcs',program='Medicaid',provider_role='billing',cohort='')])]])
def test_sql_and_python_scope_validation_both_fail_closed(api_env,supplements):
    from fraud_buster.cases.service import authorize
    from fraud_buster.api.auth import principal
    from psycopg.types.json import Jsonb
    e=api_env;c=new_case(e);c['supplements']=supplements
    with pytest.raises(Forbidden):authorize(principal(actor(e)),c)
    assert e['db'].execute('SELECT case_worklist_scopes(%s)',(Jsonb(c),)).fetchone()[0] is None


def test_api_malformed_missing_expired_and_corrupt_download(api_env):
    from datetime import datetime,timedelta,timezone
    e=api_env;c=new_case(e);client=e['client'];prefix='/v1/cases/'+c['case_id']
    assert client.post(prefix+'/supplements',json=[]).status_code==400
    assert client.post(prefix+'/supplements',json=dict(root='/etc')).status_code==400
    assert client.get(prefix+'/supplements/'+'a'*64+'/download').status_code==404
    body=dict(command_id='upload-api',expected_version=c['version'],reason='Pin record',parameters=upload(e))
    assert client.post(prefix+'/supplements',json=body,headers={'Authorization':'Bearer '+e['token'](exp=datetime.now(timezone.utc)-timedelta(seconds=5))}).status_code==401
    response=client.post(prefix+'/supplements',json=body);assert response.status_code==201
    c=get_case(e['db'],c['case_id'],actor(e));item=c['supplements'][0];path=artifact_path(item['artifact']);old=path.read_bytes()
    try:
        path.chmod(0o644);path.write_bytes(b'Changed bytes')
        assert client.get(prefix+'/supplements/'+item['supplement_id']+'/download').status_code==409
        job=request_export(e['db'],c['case_id'],actor(e),c['version'])
        assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['error_code']=='integrity_failure'
    finally:path.write_bytes(old);path.chmod(0o444)


def test_new_supplement_invalidates_ready_basis_but_scheduling_does_not(api_env):
    e=api_env;c=request(e,ready(e));rid=c['evidence_requests'][0]['request_id']
    c=execute(e,c,'request_external_readiness',conclusion='Review remaining gap')
    c=execute(e,c,'approve_readiness',actor(e,'other-reviewer',['reviewer']),basis_hash=c['approval_basis_hash']);old=c['approval_basis_hash']
    c=execute(e,c,'update_evidence_request',request_id=rid,owner='new-owner',due_date=None)
    assert c['state']=='ready_for_external_review' and c['approval_basis_hash']==old
    job=request_export(e['db'],c['case_id'],actor(e),c['version'])
    c=execute(e,c,'attach_supplement',**upload(e))
    assert c['state']=='in_review' and c['readiness'] is None and c['approval_basis_hash'] is None
    assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    assert 'supplements' not in json.loads(download_export(e['db'],job['job_id'],actor(e)))['case']


def test_request_updates_serialize_and_preserve_retry(api_env):
    import psycopg
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    e=api_env;c=request(e,new_case(e));path=e['db'].execute('SHOW search_path').fetchone()[0];barrier=Barrier(2)
    def update(index):
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as db:
            db.execute("SELECT set_config('search_path',%s,false)",(path,));barrier.wait(timeout=10)
            body=dict(command_id='request-race-'+str(index),type='update_evidence_request',expected_version=c['version'],reason='Change scheduling',evidence_refs=[],parameters=dict(request_id=c['evidence_requests'][0]['request_id'],owner='owner-'+str(index)))
            try:
                result=apply_command(db,c['case_id'],actor(e),body)
                assert apply_command(db,c['case_id'],actor(e),body)==result
                return result['version']
            except StaleVersion:return 'stale'
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(map(str,pool.map(update,[0,1])))==['3','stale']
    assert len(list_events(e['db'],c['case_id'],actor(e)))==3


def test_json_projection_retains_supplement_artifacts_from_gc(api_env,tmp_path):
    from datetime import datetime,timedelta,timezone
    from fraud_buster.contracts.identity import canonical_id
    from fraud_buster.storage.retention import garbage_collection_candidates,delete_staging_candidate
    e=api_env;root=tmp_path/'staging';root.mkdir();path=root/'pending';content=b'Unique retained supplemental source';path.write_bytes(content);digest=hashlib.sha256(content).hexdigest();run=str(uuid4());identity=canonical_id('staging_object',dict(uri=path.as_uri(),hash=digest))
    e['db'].execute("INSERT INTO pipeline_run(run_id,fingerprint,attempt,resolved_inputs,stage,status) VALUES (%s,%s,1,'{}','failed','failed')",(run,canonical_id('fixture_run',dict(run=run))))
    e['db'].execute('INSERT INTO staging_object(object_id,run_id,uri,content_hash,bytes,created_at) VALUES (%s,%s,%s,%s,%s,%s)',(identity,run,path.as_uri(),digest,len(content),datetime.now(timezone.utc)-timedelta(days=8)))
    inventory=dict(contract_version=1,staging_root=str(root),grace_days=7,items=[dict(object_id=identity,uri=path.as_uri(),sha256=digest,bytes=len(content))])
    assert garbage_collection_candidates(e['db'],inventory)==[identity]
    execute(e,new_case(e),'attach_supplement',**upload(e,content))
    assert garbage_collection_candidates(e['db'],inventory)==[]
    assert not delete_staging_candidate(e['db'],identity,inventory) and path.exists()


def test_each_additional_supplement_changes_the_material_basis(api_env):
    e=api_env;c=ready(e);c=execute(e,c,'attach_supplement',**upload(e,b'First response'))
    c=execute(e,c,'request_external_readiness',conclusion='Review first response')
    c=execute(e,c,'approve_readiness',actor(e,'second-reviewer',['reviewer']),basis_hash=c['approval_basis_hash'])
    c=execute(e,c,'attach_supplement',**upload(e,b'Second response'))
    assert len(c['supplements'])==2 and c['state']=='in_review' and c['readiness'] is None


@pytest.mark.parametrize('item',[None,1,'malformed'])
def test_nonobject_supplement_scope_fails_as_forbidden(api_env,item):
    from fraud_buster.cases.service import authorize
    from fraud_buster.api.auth import principal
    from psycopg.types.json import Jsonb
    e=api_env;c=new_case(e);c['supplements']=[item]
    with pytest.raises(Forbidden):authorize(principal(actor(e)),c)
    assert e['db'].execute('SELECT case_worklist_scopes(%s)',(Jsonb(c),)).fetchone()[0] is None


def test_received_and_resolved_require_linked_intact_response_and_new_reason(api_env):
    e=api_env;c=request(e,new_case(e));rid=c['evidence_requests'][0]['request_id'];c=execute(e,c,'update_evidence_request',request_id=rid,status='requested')
    with pytest.raises(ValueError):execute(e,c,'update_evidence_request',request_id=rid,status='received')
    c=execute(e,c,'attach_supplement',**upload(e));c=execute(e,c,'update_evidence_request',request_id=rid,status='received',response_ids=[c['supplements'][0]['supplement_id']])
    with pytest.raises(ValueError):execute(e,c,'update_evidence_request',request_id=rid,status='resolved')
    job=request_export(e['db'],c['case_id'],actor(e),c['version']);assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    package=download_export(e['db'],job['job_id'],actor(e));assert b'content_base64' not in package and upload(e)['content_base64'].encode() not in package


@pytest.mark.parametrize('version',['current','stale'])
def test_export_request_reauthorizes_all_supplement_scopes_before_retry_or_version(api_env,version):
    e=api_env;c=new_case(e);extra=dict(actor(e)['data_scopes'][0],program='Medicare');who=actor(e);who['data_scopes'].append(extra);params=upload(e);params['required_scopes'].append(extra)
    c=execute(e,c,'attach_supplement',who,**params);request_export(e['db'],c['case_id'],who,c['version'])
    with pytest.raises(Forbidden):request_export(e['db'],c['case_id'],actor(e),c['version'] if version=='current' else c['version']-1)
