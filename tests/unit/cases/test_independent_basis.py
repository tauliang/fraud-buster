"""Authority input and shared material-basis contract, without genuine attestations."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import json
from uuid import uuid4
import pytest
from fraud_buster.cases.independent import Binding,FilePersonAuthority,Start,Submission,Resolution,identity_namespace,resolve_person,material_basis
from fraud_buster.contracts.errors import Forbidden


def binding(**changes):
    now=datetime.now(timezone.utc)
    return dict(namespace='https://issuer.test',sub='account',person_id='synthetic-person',authority_id='fixture',revision='1',attestation_ref='file:///private/attestation',verified_human=True,valid_from=(now-timedelta(hours=1)).isoformat(),valid_until=(now+timedelta(hours=1)).isoformat())|changes


def test_authority_file_reload_and_namespace_are_server_owned(tmp_path):
    path=tmp_path/'registry.json';body=dict(contract_version=1,bindings=[binding()]);path.write_text(json.dumps(body));a=FilePersonAuthority(path)
    settings=dict(auth_mode='oidc',oidc_issuer='https://issuer.test',person_identity_namespace='forged',person_authority=a)
    assert resolve_person(settings,'account')['person_id']=='synthetic-person'
    assert a.resolve('https://other.test','account') is None
    with pytest.raises(Forbidden):resolve_person(settings|dict(oidc_issuer='https://other.test'),'account')
    body['bindings']=[];path.write_text(json.dumps(body))
    with pytest.raises(Forbidden):resolve_person(settings,'account')
    path.unlink()
    with pytest.raises(Forbidden):resolve_person(settings,'account')
    assert identity_namespace(dict(auth_mode='local',person_identity_namespace='operator:local'))=='operator:local'
    with pytest.raises(Forbidden):identity_namespace(dict(auth_mode='local',oidc_issuer='https://ignored.test'))
    with pytest.raises(Forbidden):resolve_person(settings|dict(person_authority=None),'account')


@pytest.mark.parametrize('change',[dict(verified_human=False),dict(revision=' '),dict(valid_from='invalid'),dict(valid_until='2000-01-01T00:00:00+00:00'),dict(valid_from='2000-01-01T00:00:00'),dict(extra='spoof')])
def test_bad_binding_rejected(change):
    with pytest.raises(ValueError):Binding.model_validate(binding(**change))


def test_authority_file_bounds_duplicates_and_untrusted_resolver(tmp_path):
    path=tmp_path/'registry.json';path.write_text(json.dumps(dict(contract_version=1,bindings=[binding(),binding()])))
    with pytest.raises(ValueError):FilePersonAuthority(path)
    path.write_bytes(b' '* (1024**2+1))
    with pytest.raises(ValueError):FilePersonAuthority(path)
    class Other:
        def resolve(self,namespace,sub):return binding(namespace='https://wrong.test')
    with pytest.raises(Forbidden):resolve_person(dict(auth_mode='oidc',oidc_issuer='https://issuer.test',person_authority=Other()),'account')
    class Expired:
        def resolve(self,namespace,sub):return binding(valid_from='2000-01-01T00:00:00+00:00',valid_until='2001-01-01T00:00:00+00:00')
    with pytest.raises(Forbidden):resolve_person(dict(auth_mode='oidc',oidc_issuer='https://issuer.test',person_authority=Expired()),'account')


@pytest.mark.parametrize('changes',[dict(command_id='bad'),dict(command_id=str(uuid4()).upper()),dict(expected_version=True),dict(reviewers=['a','a']),dict(reviewers=['a',' ']),dict(reviewers=['a','b'],namespace='spoof'),dict(reviewers=['a','x'*257])])
def test_strict_bounded_start(changes):
    with pytest.raises(ValueError):Start.model_validate(dict(command_id=str(uuid4()),expected_version=1,reviewers=['a','b'])|changes)


def test_resolution_requires_explicit_supported_conclusion():
    body=dict(command_id=str(uuid4()),expected_version=1,outcome='unresolved',rationale=' ',evidence_refs=['a'*64])
    with pytest.raises(ValueError):Submission.model_validate(body)
    with pytest.raises(ValueError):Resolution.model_validate(body|dict(rationale='Reason',status='resolved'))


def test_material_basis_is_independent_of_admin_version_and_protocol():
    case=dict(signals=[dict(scope=dict(dataset='a'),bundle_id='b')],notes=[],provider_refs_version=1,provider_refs=[dict(dossier_id='d',bundle_id='b')],evidence_requests=[dict(request_id='r',question='Q',records='Records',status='requested',response_ids=[],outcome_reason=None,owner='a',due_date=None)],provider_assessments=[dict(outcome='unresolved')])
    original=material_basis(case);changed=deepcopy(case)
    changed.update(version=999,priority='urgent',assignee='elsewhere',last_event_sequence=999,readiness=dict(any='counter'),independent_review=dict(status='comparison_available'))
    changed['evidence_requests'][0].update(owner='b',due_date='2027-01-01')
    assert material_basis(changed)==original
    for key,value in [('signals',[]),('notes',[dict(note='Correction')]),('provider_refs',[]),('provider_assessments',[dict(outcome='explained')])]:
        assert material_basis(changed|{key:value})!=original
    changed['evidence_requests'][0]['status']='unavailable';assert material_basis(changed)!=original
