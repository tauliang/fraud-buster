"""Structured standalone reasoning stays scoped, material and auditable."""
from copy import deepcopy
from uuid import uuid4
import pytest
from provider_fixture import provider_input
from fraud_buster.evidence.provider import build_provider_dossier
from fraud_buster.cases.provider_cases import register_provider_dossier,create_provider_case
from fraud_buster.cases.commands import apply_command,basis
from fraud_buster.cases.service import get_case,list_events
from fraud_buster.contracts.errors import Forbidden,IntegrityFailure,StaleVersion
from test_commands import actor
from test_records import execute,upload


def reviewing(e,p):
    b=build_provider_dossier(**p);a=actor(e)
    register_provider_dossier(e['db'],a,b,dict(artifact_root=p['artifact_root'],provider_source_roots=[p['source']['root']]))
    c=create_provider_case(e['db'],a,str(uuid4()),dict(dossier_id=b['dossier_id'],title='Synthetic standalone assessment'))
    return execute(e,execute(e,c,'triage'),'start_review')


def params(c,**changes):
    ref=c['provider_refs'][0]
    return dict(dossier_id=ref['dossier_id'],mechanism='Reporting or contractor transition',mechanism_type='reporting_pattern',observed_facts=[dict(text='Source released-line growth',kind='source_observation',evidence_ids=[ref['bundle_id']])],interpretation='Service-unit and reporting alternatives require records',explanation_checks=[dict(explanation='Reporting change',result='unknown',rationale='Obtain reporting specification',evidence_ids=[])],context_evidence_ids=[],reconciliation_rationale='National source lacks payer state and adjudication',outcome='unresolved',unresolved_questions=['Was the reporting definition changed?'],requested_records=['Service-unit specification'],supplemental_metrics=[])|changes


def test_native_assessment_api_scopes_retry_and_immutable_origin(api_env,provider_input):
    e=api_env;c=reviewing(e,provider_input);original=deepcopy(c['provider_refs'])
    body=dict(command_id=str(uuid4()),type='record_provider_assessment',expected_version=c['version'],reason='Document synthetic reasoning',evidence_refs=[original[0]['bundle_id']],parameters=params(c))
    url='/v1/cases/'+c['case_id']+'/events';headers={'Authorization':'Bearer '+e['token'](**actor(e))}
    response=e['client'].post(url,headers=headers,json=body);assert response.status_code==200,response.text
    result=response.json();assert result['provider_assessments'][0]['outcome']=='unresolved' and result['state']=='in_review' and result['disposition'] is None
    retry=e['client'].post(url,headers=headers,json=body).json()
    assert {k:v for k,v in retry.items() if k!='request_id'}=={k:v for k,v in result.items() if k!='request_id'}
    saved=get_case(e['db'],c['case_id'],actor(e));assert saved['provider_refs']==original
    assert list_events(e['db'],c['case_id'],actor(e))[-1]['parameters']['interpretation']==body['parameters']['interpretation']
    with pytest.raises(StaleVersion):apply_command(e['db'],c['case_id'],actor(e),body|dict(command_id=str(uuid4())))
    with pytest.raises(Forbidden):execute(e,saved,'record_provider_assessment',actor(e,'other'),**params(saved))
    denied=actor(e);denied['data_scopes']=[]
    assert e['client'].get('/v1/cases/'+c['case_id'],headers={'Authorization':'Bearer '+e['token'](**denied)}).status_code==403


def test_assessment_and_changed_evidence_invalidate_approval_without_closing(api_env,provider_input,tmp_path):
    from independent_fixture import authority_settings,qualified
    e=api_env;s=authority_settings(e['settings'],tmp_path/'authority.json');c=reviewing(e,provider_input);before=basis(c,'Same',[])
    def readiness(c,kind,who=None,**parameters):
        return apply_command(e['db'],c['case_id'],who or actor(e),dict(command_id=str(uuid4()),type=kind,expected_version=c['version'],reason='Synthetic readiness',evidence_refs=[],parameters=parameters),settings=s)
    c=execute(e,c,'record_provider_assessment',**params(c));assert basis(c,'Same',[])!=before
    c=qualified(e['db'],c,actor(e),s)
    c=readiness(c,'request_external_readiness',conclusion='Review this reasoning')
    c=readiness(c,'approve_readiness',actor(e,'reviewer',['reviewer']),basis_hash=c['approval_basis_hash'])
    c=execute(e,c,'record_provider_assessment',**params(c,interpretation='Corrected material interpretation'))
    assert c['state']=='in_review' and c['readiness'] is None and c['approval_basis_hash'] is None and len(c['provider_assessments'])==2
    c=qualified(e['db'],c,actor(e),s)
    c=readiness(c,'request_external_readiness',conclusion='Updated review');c=readiness(c,'approve_readiness',actor(e,'reviewer',['reviewer']),basis_hash=c['approval_basis_hash'])
    c=execute(e,c,'attach_supplement',**upload(e));assert c['state']=='in_review' and c['readiness'] is None
    c=execute(e,c,'record_provider_assessment',**params(c,outcome='data_defect'))
    assert c['disposition'] is None and c['provider_assessments'][-1]['suggested_disposition']=='data_defect'
    body=dict(command_id=str(uuid4()),type='close',expected_version=c['version'],reason='Separate explicit synthetic disposition',evidence_refs=[c['provider_refs'][0]['bundle_id']],parameters=dict(disposition='data_defect'))
    assert apply_command(e['db'],c['case_id'],actor(e),body)['disposition']=='data_defect'


def test_corrupt_or_unlinked_citation_rejected_before_assessment(api_env,provider_input):
    from fraud_buster.storage.mounts import artifact_path
    e=api_env;c=reviewing(e,provider_input)
    with pytest.raises(ValueError):execute(e,c,'record_provider_assessment',**params(c,context_evidence_ids=['0'*64]))
    c=execute(e,c,'attach_supplement',**upload(e,b'Assessment citation'));s=c['supplements'][0];path=artifact_path(s['artifact']);original=path.read_bytes();path.chmod(0o600);path.write_bytes(b'corrupt')
    try:
        with pytest.raises(IntegrityFailure):execute(e,c,'record_provider_assessment',**params(c,context_evidence_ids=[s['supplement_id']]))
    finally:
        path.write_bytes(original);path.chmod(0o444)
    assert get_case(e['db'],c['case_id'],actor(e))==c


def test_data_defect_is_a_distinct_discoverable_disposition(api_env,provider_input):
    from fraud_buster.cases.worklist import list_cases
    e=api_env;c=reviewing(e,provider_input)
    body=dict(command_id=str(uuid4()),type='close',expected_version=c['version'],reason='Synthetic source defect',evidence_refs=[c['provider_refs'][0]['bundle_id']],parameters=dict(disposition='data_defect'))
    c=apply_command(e['db'],c['case_id'],actor(e),body)
    page=list_cases(e['db'],actor(e),dict(disposition='data_defect'),None,20,secret=b'1'*32)
    assert [r['case_id'] for r in page['items']]==[c['case_id']]


def test_baseline_only_supplement_relation_is_recorded_by_api_and_frozen_in_export(api_env,provider_input):
    import json
    from pathlib import Path
    from fraud_buster.cases.exports import request_export,download_export
    from fraud_buster.cases.export_worker import run_export
    e=api_env;c=reviewing(e,provider_input);original=deepcopy(c['provider_refs'])
    supplement=upload(e,b'Synthetic baseline observation context')
    supplement.update(effective_start='2018-10-31',effective_end=None,applicability_scope=dict(npi='1234567893',provider_role='billing',program='Medicaid',state=None,service='A0001',observation_start='2018-02-01',observation_end='2018-04-30'))
    c=execute(e,c,'attach_supplement',**supplement)
    body=dict(command_id=str(uuid4()),type='record_provider_assessment',expected_version=c['version'],reason='Synthetic baseline-only reconciliation',evidence_refs=[c['provider_refs'][0]['bundle_id']],parameters=params(c,context_evidence_ids=[c['supplements'][0]['supplement_id']]))
    response=e['client'].post('/v1/cases/'+c['case_id']+'/events',headers={'Authorization':'Bearer '+e['token'](**actor(e))},json=body)
    assert response.status_code==200,response.text
    context=response.json()['provider_assessments'][0]['reconciliation']['contexts'][0]
    assert context['observation_relation']=='overlaps_primary_window'
    assert context['dossier_window']==dict(start_month='2018-01',end_month='2018-09')
    assert [m['month'] for m in context['scoring_month_action_comparisons']]==['2018-07','2018-08','2018-09']
    saved=get_case(e['db'],c['case_id'],actor(e));assert saved['provider_refs']==original
    job=request_export(e['db'],c['case_id'],actor(e),saved['version'])
    assert run_export(e['db'],job['job_id'],Path(e['settings']['artifact_root']))['state']=='complete'
    frozen=json.loads(download_export(e['db'],job['job_id'],actor(e)))['case']['provider_assessments'][0]['reconciliation']['contexts'][0]
    assert frozen==context
