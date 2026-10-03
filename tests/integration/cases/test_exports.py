"""Exports retain exact historical decisions and verified analytical inputs."""
from pathlib import Path
from uuid import uuid4
from copy import deepcopy
import json
import pytest
from fiscal_sentry.cases.exports import request_export, get_export, download_export
from fiscal_sentry.cases.export_worker import run_export
from fiscal_sentry.cases.service import get_case
from fiscal_sentry.cases.commands import apply_command
from fiscal_sentry.catalog.publication import publish_snapshot
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.contracts.errors import Forbidden, StaleVersion, IntegrityFailure, IdempotencyConflict
from test_commands import actor, signal, new_case, command, reviewing


def build(e,job):
    return run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))


def package(e,job,who=None):
    return json.loads(download_export(e['db'],job['job_id'],who or actor(e)))


def test_export_does_not_change_when_case_is_edited(api_env):
    e=api_env;c=reviewing(e);c=command(e,c,'add_note',note='Version four note')
    assert c['version']==4
    job=request_export(e['db'],c['case_id'],actor(e),4)
    command(e,c,'add_note',note='Later note not in export')
    assert build(e,job)['case_version']==4
    assert build(e,job)['last_event_sequence']==4
    data=package(e,job)
    assert data['case']['notes'][0]['note']=='Version four note'
    assert len(data['case']['notes'])==1 and len(data['events'])==4
    status=get_export(e['db'],job['job_id'],actor(e))
    assert status['current_case_version']==5 and status['case_version']==4
    assert 'root' not in json.dumps(data) and 'file://' not in json.dumps(data)


def test_repeated_execution(api_env):
    e=api_env;c=new_case(e)
    j=request_export(e['db'],c['case_id'],actor(e),1)
    assert request_export(e['db'],c['case_id'],actor(e),1)==j
    assert build(e,j)==build(e,j)
    assert e['db'].execute('SELECT count(*) FROM export_job').fetchone()==(1,)
    assert package(e,j)['case_version']==1
    assert package(e,j)['case_version']==1
    assert e['db'].execute('SELECT count(*) FROM export_download').fetchone()==(2,)


def test_changed_input_version(api_env):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1)
    c=command(e,c,'add_note',note='New version')
    with pytest.raises(StaleVersion): request_export(e['db'],c['case_id'],actor(e),1)
    other=request_export(e['db'],c['case_id'],actor(e),2)
    assert j['job_id']!=other['job_id']
    publish_snapshot(e['db'],e['clean'],'pilot',1)
    build(e,j);build(e,other)
    first=package(e,j)
    assert first['case']['signals'][0]['snapshot_id']==e['publication']['snapshot_id']
    assert first['case']['signals'][0]['signal']['config_hash']==e['publication']['bundles'][0]['candidate']['config_hash']
    assert first['bundle_manifests'][0]['bundle_id']==e['publication']['bundles'][0]['bundle_id']
    assert first['source_references']
    assert first['file_hashes']


def test_partial_failure_is_visible(api_env):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1)
    artifact=e['publication']['bundles'][0]['files'][0]['artifact'];path=artifact_path(artifact);original=path.read_bytes()
    try:
        path.unlink();path.write_bytes(b'Tampered synthetic evidence')
        result=build(e,j)
        assert result['state']=='failed' and result['error_code']=='integrity_failure' and result['artifact'] is None
        with pytest.raises(IdempotencyConflict): download_export(e['db'],j['job_id'],actor(e))
    finally: path.write_bytes(original);path.chmod(0o444)
    assert build(e,j)['state']=='failed'


def test_unauthorized_download_and_request(api_env):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1);build(e,j)
    denied=actor(e);denied['data_scopes']=[]
    with pytest.raises(Forbidden): download_export(e['db'],j['job_id'],denied)
    with pytest.raises(Forbidden): request_export(e['db'],c['case_id'],denied,1)
    assert e['db'].execute('SELECT count(*) FROM export_download').fetchone()==(0,)


def test_unavailable_export_artifact(api_env):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1)
    build(e,j)
    row=e['db'].execute('SELECT artifact FROM export_job').fetchone()[0]
    path=artifact_path(row);original=path.read_bytes()
    try:
        path.unlink()
        with pytest.raises(IntegrityFailure): download_export(e['db'],j['job_id'],actor(e))
    finally: path.write_bytes(original);path.chmod(0o444)


def test_api_case_and_export_flow(api_env):
    e=api_env;client=e['client']
    response=client.post('/v1/cases',json={'signal_ids':[signal(e)],'title':'Fictional review'},headers={'Idempotency-Key':'case-api'})
    assert response.status_code==201
    c=response.json();cid=c['case_id']
    assert client.get('/v1/cases/'+cid).json()['version']==1
    assert len(client.get('/v1/cases/'+cid+'/events').json()['items'])==1
    assert client.get('/v1/cases/'+cid+'/events?limit=101').status_code==400
    b={'command_id':'http-note','expected_version':1,'type':'add_note','reason':'Synthetic note','parameters':{'note':'New note'},'evidence_refs':[]}
    response=client.post('/v1/cases/'+cid+'/events',json=b)
    assert response.status_code==200 and response.json()['version']==2
    assert client.post('/v1/cases/'+cid+'/events',json=b|{'command_id':'stale'}).status_code==412
    response=client.post('/v1/cases/'+cid+'/exports',json={'expected_version':2})
    assert response.status_code==202 and response.headers['Location'].startswith('/v1/exports/')
    j=response.json();url=response.headers['Location']
    assert client.get(url).json()['state']=='queued'
    assert client.get(url+'/download').status_code==409
    build(e,j)
    response=client.get(url+'/download')
    assert response.status_code==200 and response.json()['case_version']==2
    assert response.headers['Cache-Control']=='no-store'
    denied={'Authorization':'Bearer '+e['token'](data_scopes=[])}
    assert client.get(url+'/download',headers=denied).status_code==403
    assert client.post('/v1/cases',json={'signal_ids':[signal(e)],'actor':'spoof'},headers={'Idempotency-Key':'bad'}).status_code==400
    assert client.post('/v1/cases',json={'signal_ids':[signal(e)]}).status_code==400
    assert client.post('/v1/cases/'+cid+'/exports',json={'expected_version':2,'actor':'spoof'}).status_code==400


def test_request_rejects_invalid_version_and_export_sql_mutation(api_env):
    import psycopg
    e=api_env;c=new_case(e)
    for value in [True,0,'1',None]:
        with pytest.raises(ValueError): request_export(e['db'],c['case_id'],actor(e),value)
    j=request_export(e['db'],c['case_id'],actor(e),1)
    with pytest.raises(psycopg.errors.CheckViolation):
        e['db'].execute("UPDATE export_job SET basis='{}'")
    build(e,j)
    with pytest.raises(psycopg.errors.CheckViolation):
        e['db'].execute("UPDATE export_job SET state='failed',artifact=NULL")


def test_export_write_failure_is_visible(api_env,tmp_path):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1)
    result=run_export(e['db'],j['job_id'],tmp_path/'absent-storage')
    assert result['state']=='failed' and result['artifact'] is None
    assert get_export(e['db'],j['job_id'],actor(e))['error_code']=='integrity_failure'


def test_export_concurrent_retry_and_outer_rollback(api_env):
    import psycopg
    from concurrent.futures import ThreadPoolExecutor
    e=api_env;c=new_case(e)
    path=e['db'].execute('SHOW search_path').fetchone()[0]
    def accept(_):
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as conn:
            conn.execute("SELECT set_config('search_path',%s,false)",(path,))
            return request_export(conn,c['case_id'],actor(e),1)
    with ThreadPoolExecutor(max_workers=2) as pool: jobs=list(pool.map(accept,[1,2]))
    assert jobs[0]['job_id']==jobs[1]['job_id']
    assert e['db'].execute('SELECT count(*) FROM export_job').fetchone()==(1,)
    c=command(e,c,'add_note',note='Next version')
    with pytest.raises(RuntimeError):
        with e['db'].transaction():
            request_export(e['db'],c['case_id'],actor(e),2)
            raise RuntimeError('Aborted request')
    assert e['db'].execute('SELECT count(*) FROM export_job').fetchone()==(1,)


def test_export_source_references_identify_revision_and_publisher(api_env):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1);build(e,j)
    refs=package(e,j)['source_references']
    source=e['publication']['context']['sources'][0]
    assert refs[0]['revision_id']==source['revision_id']
    assert refs[0]['adapter']['dataset_id']=='medicaid-provider-spending'
    assert refs[0]['artifact']['sha256']==source['artifact']['sha256']


def test_download_rejects_evidence_tampered_after_build(api_env):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1);build(e,j)
    artifact=e['publication']['bundles'][0]['files'][0]['artifact'];path=artifact_path(artifact);original=path.read_bytes()
    try:
        path.unlink();path.write_bytes(b'Tampered after packaging')
        with pytest.raises(IntegrityFailure): download_export(e['db'],j['job_id'],actor(e))
        assert e['db'].execute('SELECT count(*) FROM export_download').fetchone()==(0,)
    finally: path.write_bytes(original);path.chmod(0o444)


def test_export_events_do_not_repeat_cumulative_case_state(api_env):
    e=api_env;c=new_case(e)
    for i in range(5): c=command(e,c,'add_note',note=f'Fictional note {i}')
    j=request_export(e['db'],c['case_id'],actor(e),c['version']);build(e,j)
    data=package(e,j)
    assert len(data['events'])==6 and len(data['case']['notes'])==5
    assert all('result' not in item for item in data['events'])
    assert data['events'][-1]['parameters']['note']=='Fictional note 4'


def test_export_acceptance_rejects_oversized_basis_without_job(api_env):
    from fiscal_sentry.contracts.errors import FiscalSentryError
    e=api_env;c=new_case(e)
    for _ in range(3): c=command(e,c,'add_note',note='Fictional'*1000)
    with pytest.raises(FiscalSentryError) as exc:
        request_export(e['db'],c['case_id'],actor(e),c['version'],budget_bytes=1024)
    assert exc.value.code=='capacity_exceeded'
    assert e['db'].execute('SELECT count(*) FROM export_job').fetchone()==(0,)


def test_export_worker_records_bounded_serialization_failure(api_env):
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1)
    result=run_export(e['db'],j['job_id'],Path(e['settings']['artifact_root']),budget_bytes=1024)
    assert result['state']=='failed' and result['error_code']=='capacity_exceeded' and result['artifact'] is None
