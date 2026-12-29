"""S6 packets freeze complete source evidence and an inert readable companion."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from uuid import uuid4
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from provider_fixture import provider_input
from fraud_buster.cases.exports import request_export, download_export
from fraud_buster.cases import exports

def download_summary_export(*args):
    return exports.download_summary_export(*args)
from fraud_buster.cases.export_worker import run_export
from fraud_buster.cases.provider_cases import register_provider_dossier, create_provider_case
from fraud_buster.cases.commands import apply_command
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure, IdempotencyConflict
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.storage.mounts import artifact_path


def standalone(db, p, *, many=False):
    from fraud_buster.evidence.provider import build_provider_dossier
    if many:
        path=Path(p['source']['root'])/'original.parquet'
        rows=[]
        for month,count in p['monthly_counts'].items():
            rows.extend(dict(BILLING_PROVIDER_NPI_NUM=p['subject']['npi'],SERVICING_PROVIDER_NPI_NUM=str(1000000000+i),HCPCS_CODE=p['subject']['code'],CLAIM_FROM_MONTH=month,TOTAL_CLAIM_LINES=count) for i in range(24))
        pq.write_table(pa.Table.from_pylist(rows),path,row_group_size=31)
        digest=hashlib.sha256(path.read_bytes()).hexdigest();revision=canonical_id('dataset_revision',dict(dataset_id='medicaid-provider-spending',artifact_hash=digest))
        p=deepcopy(p);p['source'].update(sha256=digest,bytes=path.stat().st_size,revision_id=revision);p['scope']['revision_ids']=[revision]
        p['monthly_counts']={month:n*24 for month,n in p['monthly_counts'].items()}
        p['locators']=[dict(source_revision_id=revision,physical_ordinal=i,row_group=i//31,row_in_group=i%31,source_row_id=canonical_id('source_row',dict(revision_id=revision,row_group=i//31,row_in_group=i%31))) for i in range(len(rows))]
    p['coverage'].update(selection_id='a'*64,selector_hashes={'relative_growth.sql':'b'*64},input_digests={'report':'c'*64})
    b=build_provider_dossier(**p);actor=dict(sub='analyst',roles=['analyst'],data_scopes=[p['scope']]);settings=dict(artifact_root=p['artifact_root'],provider_source_roots=[p['source']['root']])
    register_provider_dossier(db,actor,b,settings)
    c=create_provider_case(db,actor,'summary',dict(dossier_id=b['dossier_id'],title='<script>unsafe()</script> source investigation'))
    return c,b,actor


def test_complete_manifest_not_ui_preview_and_frozen_escaped_summary(db,provider_input):
    c,b,a=standalone(db,provider_input,many=True);j=request_export(db,c['case_id'],a,1)
    later=apply_command(db,c['case_id'],a,dict(command_id=str(uuid4()),type='add_note',expected_version=1,reason='Material correction',parameters=dict(note='LATER-CANARY'),evidence_refs=[]))
    result=run_export(db,j['job_id'],provider_input['artifact_root'])
    assert result['state']=='complete' and result['summary_artifact']['sha256']
    data=download_export(db,j['job_id'],a);html=download_summary_export(db,j['job_id'],a)
    manifest=json.loads(data)['machine_manifest'];origin=manifest['provider_dossiers'][0]
    assert manifest['contract_version']==1 and manifest['basis_hash']==json.loads(data)['basis_hash']
    assert len(origin['original_rows'])==origin['row_count']==216
    assert origin['original_rows'][-1]['physical_ordinal']==215
    assert origin['original_rows'][-1]['source_row_id']==canonical_id('source_row',dict(revision_id=b['source']['revision_id'],row_group=6,row_in_group=29))
    assert origin['selection_provenance']['selection_id']=='a'*64
    assert origin['source']['sha256']==b['source']['sha256']
    assert json.loads(data)['summary_artifact']==result['summary_artifact']
    assert b'LATER-CANARY' not in data+html and b'<script>unsafe()' not in html and b'&lt;script&gt;unsafe()' in html
    assert b"default-src 'none'" in html and b'Service units: unknown' in html
    assert b'Recorded workflow state' in html and b'at export acceptance' in html
    assert b'No qualified independent review' in html
    assert b'file://' not in data+html
    assert run_export(db,j['job_id'],provider_input['artifact_root'])==result
    assert download_export(db,j['job_id'],a)==data and download_summary_export(db,j['job_id'],a)==html
    with pytest.raises(Forbidden):download_summary_export(db,j['job_id'],a|dict(data_scopes=[]))


def test_summary_capacity_missing_evidence_and_two_artifact_integrity(db,provider_input):
    c,b,a=standalone(db,provider_input);j=request_export(db,c['case_id'],a,1)
    with pytest.raises(IdempotencyConflict):download_summary_export(db,j['job_id'],a)
    # Basis fits; aggregate JSON and HTML is deliberately larger than this bound.
    basis_bytes=db.execute('SELECT octet_length(basis::text) FROM export_job WHERE job_id=%s',(j['job_id'],)).fetchone()[0]
    result=run_export(db,j['job_id'],provider_input['artifact_root'],budget_bytes=basis_bytes+1000)
    assert result['state']=='failed' and result['error_code']=='capacity_exceeded'
    assert result['artifact'] is None and result.get('summary_artifact') is None
    c=apply_command(db,c['case_id'],a,dict(command_id=str(uuid4()),type='add_note',expected_version=1,reason='Retry distinct version',parameters=dict(note='Source remains pinned'),evidence_refs=[]))
    j=request_export(db,c['case_id'],a,2);result=run_export(db,j['job_id'],provider_input['artifact_root'])
    summary=db.execute('SELECT summary_artifact FROM export_job WHERE job_id=%s',(j['job_id'],)).fetchone()[0]
    path=artifact_path(summary);raw=path.read_bytes();path.unlink();path.write_bytes(b'corrupt')
    try:
        with pytest.raises(IntegrityFailure):download_summary_export(db,j['job_id'],a)
        with pytest.raises(IntegrityFailure):download_export(db,j['job_id'],a)
        with pytest.raises(IntegrityFailure):run_export(db,j['job_id'],provider_input['artifact_root'])
        assert db.execute('SELECT count(*) FROM export_download').fetchone()[0]==0
    finally:path.unlink();path.write_bytes(raw);path.chmod(0o444)
    row_path=artifact_path(b['row_map']);row_path.unlink()
    with pytest.raises(IntegrityFailure):download_summary_export(db,j['job_id'],a)


def test_summary_api_attachment_and_legacy_null_compatibility(api_env):
    from test_commands import actor,new_case
    from psycopg.types.json import Jsonb
    from fraud_buster.storage.artifacts import commit_artifact
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1)
    legacy=Path(e['settings']['artifact_root'])/'legacy.json';legacy.write_bytes(b'{"legacy":"exact bytes"}\n')
    art=commit_artifact(legacy,e['settings']['artifact_root'],hashlib.sha256(legacy.read_bytes()).hexdigest())
    e['db'].execute("UPDATE export_job SET state='complete',artifact=%s WHERE job_id=%s",(Jsonb(art),j['job_id']))
    result=run_export(e['db'],j['job_id'],e['settings']['artifact_root'])
    assert result.get('summary_artifact') is None
    assert download_export(e['db'],j['job_id'],actor(e))==b'{"legacy":"exact bytes"}\n'
    assert e['client'].get('/v1/exports/'+j['job_id']+'/summary').status_code==404
    c=apply_command(e['db'],c['case_id'],actor(e),dict(command_id=str(uuid4()),type='add_note',expected_version=1,reason='New packet',parameters=dict(note='Readable'),evidence_refs=[]))
    j=request_export(e['db'],c['case_id'],actor(e),2);run_export(e['db'],j['job_id'],e['settings']['artifact_root'])
    url='/v1/exports/'+j['job_id']+'/summary';res=e['client'].get(url)
    assert res.status_code==200 and res.headers['content-type'].startswith('text/html')
    assert res.headers['cache-control']=='no-store' and 'attachment;' in res.headers['content-disposition']
    assert "default-src 'none'" in res.headers['content-security-policy']
    assert e['client'].get(url,headers={'Authorization':'Bearer '+e['token'](data_scopes=[])}).status_code==403


from test_independent import trusted


def test_summary_preserves_pending_cutoff_and_recipient_recomputable_disclosed_basis(trusted,provider_input):
    from test_independent import start,submit,current
    from test_commands import actor,command
    from test_provider_assessments import reviewing,params
    from test_records import execute,upload
    e,s,_=trusted;c=reviewing(e,provider_input)
    c=execute(e,c,'create_evidence_request',question='<img src=x onerror=canary()>',records='Unit definitions',owner='Demonstrator')
    c=execute(e,c,'attach_supplement',**upload(e,b'{"untrusted":"ARBITRARY-UPLOADED-JSON"}'))
    c=execute(e,c,'record_provider_assessment',**params(c))
    r=start(e,s,c);submit(e,s,c,r,'r1');c=current(e,c)
    pending=request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s)
    submit(e,s,c,r,'r2');c=current(e,c)
    disclosed=request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s)
    c=command(e,c,'add_note',note='POST-ACCEPTANCE-CANARY')
    for job in [pending,disclosed]:
        assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    hidden=download_export(e['db'],pending['job_id'],actor(e))+download_summary_export(e['db'],pending['job_id'],actor(e))
    assert b'FENNEC-9472' not in hidden and b'POST-ACCEPTANCE-CANARY' not in hidden
    packet=json.loads(download_export(e['db'],disclosed['job_id'],actor(e)));html=download_summary_export(e['db'],disclosed['job_id'],actor(e))
    review=packet['independent_reviews']['rounds'][0]
    assert review['public_material_hash_version']==1
    assert review['public_material_hash']==canonical_id('independent_public_material_v1',review['frozen_material'])
    assert review['internal_material_hash']!=review['public_material_hash']
    assert packet['machine_manifest']['independent_reviews']==packet['independent_reviews']
    assert review['qualified'] and 'POST-ACCEPTANCE-CANARY' not in json.dumps(review)
    assert b'FENNEC-9472' in html and b'ARBITRARY-UPLOADED-JSON' not in html
    assert b'&lt;img src=x onerror=canary()&gt;' in html and b'<img src=x' not in html
    assert packet['machine_manifest']['evidence_requests'][0]['status']=='draft'
    assert packet['machine_manifest']['supplements'][0]['qualification']=='provisional'
    assert packet['machine_manifest']['provider_assessments'][0]['source_measurement']['service_units']=='unknown'


def test_combined_budget_and_json_commit_failure_publish_neither_descriptor(db,provider_input,monkeypatch):
    from fraud_buster.cases import export_worker
    c,b,a=standalone(db,provider_input);first=request_export(db,c['case_id'],a,1)
    done=run_export(db,first['job_id'],provider_input['artifact_root'])
    c=apply_command(db,c['case_id'],a,dict(command_id=str(uuid4()),type='add_note',expected_version=1,reason='Next bounded packet',parameters=dict(note='Frozen next version'),evidence_refs=[]))
    second=request_export(db,c['case_id'],a,2)
    inputs=db.execute('SELECT octet_length(basis::text) FROM export_job WHERE job_id=%s',(second['job_id'],)).fetchone()[0]+b['row_map']['bytes']
    budget=max(inputs,done['artifact']['bytes'],done['summary_artifact']['bytes'])+4096
    assert budget<done['artifact']['bytes']+done['summary_artifact']['bytes']
    failed=run_export(db,second['job_id'],provider_input['artifact_root'],budget_bytes=budget)
    assert failed['state']=='failed' and failed['error_code']=='capacity_exceeded'
    assert db.execute('SELECT artifact,summary_artifact FROM export_job WHERE job_id=%s',(second['job_id'],)).fetchone()==(None,None)
    c=apply_command(db,c['case_id'],a,dict(command_id=str(uuid4()),type='add_note',expected_version=2,reason='IO failure case',parameters=dict(note='No partial publication'),evidence_refs=[]))
    third=request_export(db,c['case_id'],a,3)
    def unavailable(*args):raise OSError('Unavailable JSON staging')
    monkeypatch.setattr(export_worker,'write_json',unavailable)
    failed=run_export(db,third['job_id'],provider_input['artifact_root'])
    assert failed['state']=='failed' and failed['error_code']=='integrity_failure'
    assert db.execute('SELECT artifact,summary_artifact FROM export_job WHERE job_id=%s',(third['job_id'],)).fetchone()==(None,None)


def test_whole_packet_summary_scopes_include_provisional_records(api_env,provider_input):
    from test_commands import actor
    from test_records import execute,upload
    from test_provider_assessments import reviewing
    e=api_env;c=reviewing(e,provider_input);narrow=actor(e);broad=actor(e);extra=narrow['data_scopes'][0]|dict(program='Medicare');broad['data_scopes'].append(extra)
    c=execute(e,c,'attach_supplement',broad,**(upload(e)|dict(required_scopes=[extra])))
    job=request_export(e['db'],c['case_id'],broad,c['version']);run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))
    with pytest.raises(Forbidden):download_summary_export(e['db'],job['job_id'],narrow)
    assert e['db'].execute('SELECT count(*) FROM export_download').fetchone()[0]==0
    assert b'provisional' in download_summary_export(e['db'],job['job_id'],broad)


def test_recorded_ready_state_does_not_claim_current_qualified_review(trusted,provider_input):
    from test_independent import start,submit,current,readiness
    from test_commands import actor
    from test_provider_assessments import reviewing
    e,s,path=trusted;c=reviewing(e,provider_input);r=start(e,s,c);submit(e,s,c,r,'r1');submit(e,s,c,r,'r2');c=current(e,c)
    c=readiness(e,s,c,'request_external_readiness',conclusion='Synthetic workflow readiness')
    c=readiness(e,s,c,'approve_readiness','r3',basis_hash=c['approval_basis_hash'])
    entries=json.loads(path.read_text());entries['bindings']=[b for b in entries['bindings'] if b['sub']!='r1'];path.write_text(json.dumps(entries))
    job=request_export(e['db'],c['case_id'],actor(e),c['version'],settings=s);run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))
    packet=json.loads(download_export(e['db'],job['job_id'],actor(e)));html=download_summary_export(e['db'],job['job_id'],actor(e))
    assert packet['case']['state']=='ready_for_external_review'
    assert not packet['independent_reviews']['rounds'][0]['qualified']
    assert b'Recorded workflow state' in html and b'ready_for_external_review' in html
    assert b'No qualified independent review at export acceptance' in html


def test_manifest_never_truncates_on_input_output_or_corrupt_rowmap(db,provider_input):
    from fraud_buster.cases.export_summary import machine_manifest,readable_summary
    from fraud_buster.cases.limits import Capacity
    c,b,a=standalone(db,provider_input,many=True);basis=dict(case=c)
    with pytest.raises(Capacity):machine_manifest(basis,'a'*64,b['row_map']['bytes']-1)
    with pytest.raises(Capacity):machine_manifest(basis,'a'*64,b['row_map']['bytes']+1)
    wrong=deepcopy(basis);wrong['case']['provider_refs'][0]['bundle']['rows']-=1
    with pytest.raises(IntegrityFailure):machine_manifest(wrong,'a'*64,100*1024**2)
    package=dict(case=c,machine_manifest=machine_manifest(basis,'a'*64,100*1024**2),basis_hash='a'*64,case_version=1,source_references=[],file_hashes=[])
    with pytest.raises(Capacity):readable_summary(package,budget=100)
    # A compact HTML budget must also apply to escaped per-section JSON.
    with pytest.raises(Capacity):readable_summary(package,budget=5000)
    path=artifact_path(b['row_map']);path.unlink();path.write_bytes(b'invalid parquet')
    with pytest.raises(IntegrityFailure):machine_manifest(basis,'a'*64,100*1024**2)


def test_download_rechecks_the_returned_bytes_and_complete_summary_is_immutable(db,provider_input,monkeypatch):
    import psycopg
    c,b,a=standalone(db,provider_input);job=request_export(db,c['case_id'],a,1);done=run_export(db,job['job_id'],provider_input['artifact_root'])
    with pytest.raises(psycopg.errors.CheckViolation):db.execute("UPDATE export_job SET summary_artifact=NULL WHERE job_id=%s",(job['job_id'],))
    descriptor=db.execute('SELECT summary_artifact FROM export_job WHERE job_id=%s',(job['job_id'],)).fetchone()[0]
    path=artifact_path(descriptor);path.unlink();path.write_bytes(b'changed after descriptor verification')
    # Simulate a replacement between the descriptor integrity check and the read.
    monkeypatch.setattr(exports,'verify_artifact',lambda artifact:True)
    with pytest.raises(IntegrityFailure):download_summary_export(db,job['job_id'],a)
    assert db.execute('SELECT count(*) FROM export_download').fetchone()[0]==0
