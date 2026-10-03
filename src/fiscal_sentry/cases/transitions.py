"""Typed review commands and the explicit human decision state machine."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from fiscal_sentry.contracts.errors import IdempotencyConflict

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

class Note(Strict):
    note: str=Field(min_length=1,max_length=10000)
    corrects_sequence: int|None=Field(default=None,ge=1)
class Assign(Strict):
    assignee: str=Field(min_length=1,max_length=256)
class Attach(Strict):
    signal_id: str=Field(pattern=r'^[0-9a-f]{64}$')
class Close(Strict):
    disposition: Literal['no_issue','duplicate','insufficient_evidence','further_review','referred']
    duplicate_case_id: str|None=None
class RequestReadiness(Strict):
    conclusion: str=Field(min_length=1,max_length=10000)
class Approve(Strict):
    basis_hash: str=Field(pattern=r'^[0-9a-f]{64}$')
class Command(Strict):
    command_id: str=Field(min_length=1,max_length=128)
    type: Literal['add_note','assign','attach_signal','triage','start_review','close','request_external_readiness','approve_readiness','return_to_review','reopen']
    expected_version: int=Field(ge=1)
    reason: str=Field(min_length=1,max_length=10000)
    evidence_refs: list[str]=Field(default_factory=list,max_length=100)
    parameters: dict=Field(default_factory=dict)

MODELS={'add_note':Note,'assign':Assign,'attach_signal':Attach,'close':Close,
        'request_external_readiness':RequestReadiness,'approve_readiness':Approve}


def normalize(body):
    result=Command.model_validate(body).model_dump()
    result['parameters']=MODELS.get(result['type'],Strict).model_validate(result['parameters']).model_dump()
    if not result['reason'].strip() or not result['command_id'].strip(): raise ValueError('Command text is required')
    for value in result['parameters'].values():
        if isinstance(value,str) and not value.strip(): raise ValueError('Parameter text is required')
    if len(set(result['evidence_refs']))!=len(result['evidence_refs']): raise ValueError('Duplicate evidence reference')
    return result


def target(state,kind):
    transitions={'triage':{'open':'triaged'},'start_review':{'triaged':'in_review'},
        'close':{'open':'closed','in_review':'closed','ready_for_external_review':'closed'},
        'request_external_readiness':{'in_review':'in_review'},
        'approve_readiness':{'in_review':'ready_for_external_review'},
        'return_to_review':{'ready_for_external_review':'in_review'},'reopen':{'closed':'in_review'}}
    if kind in {'add_note','assign','attach_signal'}: return state
    if state not in transitions[kind]: raise IdempotencyConflict('Command is not valid in the current case state')
    return transitions[kind][state]
