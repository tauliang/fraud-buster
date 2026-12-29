"""Typed review commands and the explicit human decision state machine."""
from typing import Literal
from fraud_buster.cases.records import CreateEvidenceRequest, UpdateEvidenceRequest, AttachSupplement
from fraud_buster.cases.assessments import ProviderAssessment
from pydantic import BaseModel, ConfigDict, Field
from fraud_buster.contracts.errors import IdempotencyConflict

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

class Note(Strict):
    note: str=Field(min_length=1,max_length=10000)
    corrects_sequence: int|None=Field(default=None,ge=1)
class Assign(Strict):
    assignee: str=Field(min_length=1,max_length=256)
class Priority(Strict):
    priority: Literal['normal','low','high','urgent']
class Attach(Strict):
    signal_id: str=Field(pattern=r'^[0-9a-f]{64}$')
class AttachProvider(Strict):
    dossier_id: str=Field(pattern=r'^[0-9a-f]{64}$')
class Close(Strict):
    disposition: Literal['no_issue','data_defect','duplicate','insufficient_evidence','further_review','referred']
    duplicate_case_id: str|None=None
class RequestReadiness(Strict):
    conclusion: str=Field(min_length=1,max_length=10000)
class Approve(Strict):
    basis_hash: str=Field(pattern=r'^[0-9a-f]{64}$')
class ClusterReview(Strict):
    snapshot_id:str=Field(pattern=r'^[0-9a-f]{64}$')
    member_npi:str=Field(pattern=r'^[12][0-9]{9}$')
    mechanism:str=Field(min_length=1,max_length=2000)
    benign_checks:list[str]=Field(min_length=1,max_length=20)
    source_observation_ids:list[str]=Field(min_length=1,max_length=100)
    fact_ids:list[str]=Field(max_length=100)
    disposition:Literal['supported_concern','unresolved','benign','data_defect']
    central_mechanism:bool=False
    independent_corroboration:bool=False
    review_seconds:int=Field(ge=0,le=86400)

class Command(Strict):
    command_id: str=Field(min_length=1,max_length=128)
    type: Literal['record_provider_assessment','create_evidence_request','update_evidence_request','attach_supplement','record_cluster_assessment','add_note','assign','unassign','claim','set_priority','attach_signal','attach_provider','triage','start_review','close','request_external_readiness','approve_readiness','return_to_review','reopen']
    expected_version: int=Field(ge=1)
    reason: str=Field(min_length=1,max_length=10000)
    evidence_refs: list[str]=Field(default_factory=list,max_length=100)
    parameters: dict=Field(default_factory=dict)

MODELS={'record_provider_assessment':ProviderAssessment,'create_evidence_request':CreateEvidenceRequest,'update_evidence_request':UpdateEvidenceRequest,'attach_supplement':AttachSupplement,'record_cluster_assessment':ClusterReview,'add_note':Note,'assign':Assign,'set_priority':Priority,'attach_signal':Attach,'attach_provider':AttachProvider,'close':Close,
        'request_external_readiness':RequestReadiness,'approve_readiness':Approve}


def normalize(body):
    result=Command.model_validate(body).model_dump()
    result['parameters']=MODELS.get(result['type'],Strict).model_validate(result['parameters']).model_dump(exclude_unset=result['type']=='update_evidence_request')
    if not result['reason'].strip() or not result['command_id'].strip():
        raise ValueError('Command text is required')
    for value in result['parameters'].values():
        if isinstance(value,str) and not value.strip():
            raise ValueError('Parameter text is required')
    if len(set(result['evidence_refs']))!=len(result['evidence_refs']):
        raise ValueError('Duplicate evidence reference')
    return result


def target(state,kind):
    transitions={'record_provider_assessment':{'in_review':'in_review','ready_for_external_review':'in_review'},'record_cluster_assessment':{'in_review':'in_review'},'triage':{'open':'triaged'},'start_review':{'triaged':'in_review'},
        'close':{'open':'closed','in_review':'closed','ready_for_external_review':'closed'},
        'request_external_readiness':{'in_review':'in_review'},
        'approve_readiness':{'in_review':'ready_for_external_review'},
        'return_to_review':{'ready_for_external_review':'in_review'},'reopen':{'closed':'in_review'}}
    if kind in {'create_evidence_request','update_evidence_request','attach_supplement','add_note','assign','unassign','claim','set_priority','attach_signal','attach_provider'}: return state
    if state not in transitions[kind]:
        raise IdempotencyConflict('Command is not valid in the current case state')
    return transitions[kind][state]
