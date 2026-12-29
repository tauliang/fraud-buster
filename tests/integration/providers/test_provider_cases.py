from copy import deepcopy
import json
from uuid import uuid4
import pytest
from fraud_buster.evidence.provider import build_provider_dossier
from fraud_buster.cases.provider_cases import register_provider_dossier,create_provider_case
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.service import get_case
from fraud_buster.cases.exports import request_export,download_export
from fraud_buster.cases.export_worker import run_export
from fraud_buster.contracts.errors import Forbidden,IdempotencyConflict,IntegrityFailure,StaleVersion


def setup(db,p):
    b=build_provider_dossier(**p);actor=dict(sub='analyst',roles=['analyst'],data_scopes=[p['scope']]);settings=dict(artifact_root=p['artifact_root'],provider_source_roots=[p['source']['root']])
    register_provider_dossier(db,actor,b,settings)
    return b,actor,settings


def test_registration_and_case_creation_are_idempotent_without_signals(db,provider_input):
    b,a,s=setup(db,provider_input)
    assert register_provider_dossier(db,a,b,s)==dict(dossier_id=b['dossier_id'],bundle_id=b['bundle_id'],status='already_registered')
    body=dict(dossier_id=b['dossier_id'],title='Standalone review');c=create_provider_case(db,a,'one',body)
    assert c==create_provider_case(db,a,'one',body)
    assert c['state']=='open' and c['signals']==[] and c['notes']==[] and c['readiness'] is None
    ref=c['provider_refs'][0];assert ref['scope']==provider_input['scope'] and ref['required_scopes']==[provider_input['scope']]
    assert ref['bundle_id']==b['bundle_id'] and ref['subject']==b['subject'] and ref['window']==b['window']
    assert db.execute('SELECT count(*) FROM review_event').fetchone()[0]==1
    with pytest.raises(IdempotencyConflict):create_provider_case(db,a,'one',body|dict(title='Different'))
    with pytest.raises(Forbidden):get_case(db,c['case_id'],a|dict(data_scopes=[]))
    # Same NPI does not implicitly merge independent investigations.
    assert create_provider_case(db,a,'two',body)['case_id']!=c['case_id']


def test_trusted_roots_scope_and_tampering_rejected(db,provider_input):
    b=build_provider_dossier(**provider_input);a=dict(sub='a',roles=['analyst'],data_scopes=[provider_input['scope']]);s=dict(artifact_root=provider_input['artifact_root'],provider_source_roots=[provider_input['source']['root']])
    for wrong in [s|dict(artifact_root=provider_input['artifact_root'].parent),s|dict(provider_source_roots=[])]:
        with pytest.raises(Forbidden):register_provider_dossier(db,a,b,wrong)
    with pytest.raises(Forbidden):register_provider_dossier(db,a|dict(data_scopes=[]),b,s)
    with pytest.raises(IntegrityFailure):register_provider_dossier(db,a,b|dict(rows=3),s)


def test_attachment_version_idempotency_and_export_pin(db,provider_input):
    b,a,s=setup(db,provider_input);c=create_provider_case(db,a,'one',dict(dossier_id=b['dossier_id'],title='Review'))
    changed=deepcopy(provider_input);changed['hypothesis']='Separate window hypothesis';other=build_provider_dossier(**changed);register_provider_dossier(db,a,other,s)
    command=dict(command_id=str(uuid4()),type='attach_provider',expected_version=1,reason='Additional verified observation',evidence_refs=[],parameters=dict(dossier_id=other['dossier_id']))
    updated=apply_command(db,c['case_id'],a,command);assert len(updated['provider_refs'])==2
    assert apply_command(db,c['case_id'],a,command)==updated
    with pytest.raises(IdempotencyConflict):apply_command(db,c['case_id'],a,command|dict(command_id=str(uuid4()),expected_version=2))
    with pytest.raises(StaleVersion):apply_command(db,c['case_id'],a,command|dict(command_id=str(uuid4())))
    job=request_export(db,c['case_id'],a,2);assert run_export(db,job['job_id'],provider_input['artifact_root'])['state']=='complete'
    packet=json.loads(download_export(db,job['job_id'],a));assert len(packet['provider_dossiers'])==2 and packet['source_references']
    assert 'file://' not in json.dumps(packet) and str(provider_input['artifact_root'].parent) not in json.dumps(packet)


def test_api_native_intake_authorization_and_no_filesystem_registration(api_env,provider_input):
    e=api_env;b,a,s=setup(e['db'],provider_input);client=e['client'];client.headers['Authorization']='Bearer '+e['token'](data_scopes=a['data_scopes'])
    listing=client.get('/v1/provider-dossiers');assert listing.status_code==200 and listing.json()['items'][0]['dossier_id']==b['dossier_id']
    detail=client.get('/v1/provider-dossiers/'+b['dossier_id']);assert detail.status_code==200 and detail.json()['dossier']['calculation']['scoring_counts']==[101,120,150]
    assert 'file://' not in detail.text and str(provider_input['artifact_root'].parent) not in detail.text
    created=client.post('/v1/provider-cases',headers={'Idempotency-Key':'api'},json=dict(dossier_id=b['dossier_id'],title='Review'))
    assert created.status_code==201 and created.json()['provider_refs_version']==1
    assert client.post('/v1/provider-dossiers',json=b).status_code==405
    assert client.get('/v1/provider-dossiers?limit=101').status_code==400
    client.headers['Authorization']='Bearer '+e['token'](data_scopes=[])
    assert client.get('/v1/provider-dossiers').json()['items']==[]
    assert client.get('/v1/provider-dossiers/'+b['dossier_id']).status_code==403


def test_invalid_creation_and_missing_pinned_bytes_fail_explicitly(db,provider_input):
    from fraud_buster.cases.provider_cases import pin_provider
    from fraud_buster.api.auth import principal
    from fraud_buster.storage.mounts import artifact_path
    b,a,s=setup(db,provider_input)
    with pytest.raises(ValueError):create_provider_case(db,a,' ',dict(dossier_id=b['dossier_id'],title='Review'))
    with pytest.raises(ValueError):pin_provider(db,'bad',principal(a))
    path=artifact_path(b['row_map']);path.chmod(0o600);original=path.read_bytes();path.write_bytes(b'X'+original[1:])
    with pytest.raises(IntegrityFailure):pin_provider(db,b['dossier_id'],principal(a))


def test_provider_material_changes_invalidate_readiness_and_corrupt_source_blocks_exports(db,provider_input,tmp_path):
    from fraud_buster.storage.mounts import artifact_path
    from independent_fixture import authority_settings,qualified
    b,a,s=setup(db,provider_input);s=authority_settings(s|dict(auth_mode='oidc',oidc_issuer='https://synthetic.test'),tmp_path/'authority.json');c=create_provider_case(db,a,'material',dict(dossier_id=b['dossier_id'],title='Review'))
    def command(case,actor,kind,**params):
        return apply_command(db,case['case_id'],actor,dict(command_id=str(uuid4()),type=kind,expected_version=case['version'],reason='Verified provider evidence review',evidence_refs=[p['bundle_id'] for p in case['provider_refs']],parameters=params),settings=s)
    c=command(c,a,'triage');c=command(c,a,'start_review');c=qualified(db,c,a,s);c=command(c,a,'request_external_readiness',conclusion='Further evidence is needed')
    c=command(c,a|dict(sub='reviewer',roles=['reviewer']),'approve_readiness',basis_hash=c['approval_basis_hash'])
    assert c['state']=='ready_for_external_review'
    before=request_export(db,c['case_id'],a,c['version']);assert run_export(db,before['job_id'],provider_input['artifact_root'])['state']=='complete'
    changed=deepcopy(provider_input);changed['hypothesis']='New material observation';other=build_provider_dossier(**changed);register_provider_dossier(db,a,other,s)
    c=command(c,a,'attach_provider',dossier_id=other['dossier_id']);assert c['state']=='in_review' and c['approval_basis_hash'] is None
    assert db.execute('SELECT count(*) FROM review_approval WHERE valid').fetchone()[0]==0
    source=provider_input['artifact_root'].parent/'original.parquet';original=source.read_bytes()
    try:
        source.write_bytes(b'X'+original[1:])
        with pytest.raises(IntegrityFailure):command(c,a,'request_external_readiness',conclusion='Cannot rely on changed source')
        with pytest.raises(IntegrityFailure):download_export(db,before['job_id'],a)
        job=request_export(db,c['case_id'],a,c['version']);assert run_export(db,job['job_id'],provider_input['artifact_root'])['state']=='failed'
    finally:source.write_bytes(original)

@pytest.mark.parametrize('change',[
    dict(reason=' '),dict(command_id=' '),dict(type='assign',parameters=dict(assignee=' ')),dict(duplicate_evidence=True),
])
def test_invalid_provider_commands_leave_case_and_audit_unchanged(db,provider_input,change):
    b,a,s=setup(db,provider_input);c=create_provider_case(db,a,'invalid-command',dict(dossier_id=b['dossier_id'],title='Review'))
    body=dict(command_id=str(uuid4()),type='add_note',expected_version=1,reason='Source review',evidence_refs=[b['bundle_id']],parameters=dict(note='Factual observation'))
    if change.get('duplicate_evidence'):body['evidence_refs']*=2
    else:body.update(change)
    with pytest.raises(ValueError):apply_command(db,c['case_id'],a,body)
    assert get_case(db,c['case_id'],a)==c
    assert db.execute('SELECT count(*) FROM review_event WHERE case_id=%s',(c['case_id'],)).fetchone()[0]==1


def test_explicit_unassigned_creation_legacy_hash_and_scoped_provider_discovery(db,provider_input):
    from fraud_buster.cases.worklist import list_cases,related_cases
    from fraud_buster.contracts.identity import canonical_id
    b,a,s=setup(db,provider_input);body=dict(dossier_id=b['dossier_id'],title='Review')
    legacy=create_provider_case(db,a,'legacy',body)
    assert create_provider_case(db,a,'legacy',body|dict(unassigned=False))==legacy
    assert db.execute('SELECT body_hash FROM review_case WHERE case_id=%s',(legacy['case_id'],)).fetchone()[0]==canonical_id('provider_case_creation',body)
    queued=create_provider_case(db,a,'unassigned',body|dict(unassigned=True));assert queued['assignee']==''
    kwargs=dict(secret=b'provider-worklist-fixture-32bytes!')
    page=list_cases(db,a,dict(billing_npi=b['subject']['npi'],code=b['subject']['code'],end_month=b['window']['end_month']),None,1,**kwargs)
    assert page['total']==2 and page['items'][0]['case_id']==legacy['case_id']
    assert related_cases(db,a,dict(dossier_id=b['dossier_id']),None,50,**kwargs)['total']==2
    assert related_cases(db,a|dict(data_scopes=[]),dict(dossier_id=b['dossier_id']),None,50,**kwargs)['total']==0
    owned=apply_command(db,queued['case_id'],a,dict(command_id=str(uuid4()),type='claim',expected_version=1,reason='Investigate this provider',parameters={}))
    assert owned['assignee']==a['sub'] and owned['provider_refs']==queued['provider_refs']
