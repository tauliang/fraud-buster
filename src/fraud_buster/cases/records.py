"""Provisional source records and tracked gaps; integrity is not qualification."""
from copy import deepcopy
import base64
import binascii
from datetime import date, datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import stat
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from fraud_buster.contracts.errors import IntegrityFailure, IdempotencyConflict
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.storage.artifacts import ArtifactManifest, commit_artifact, _root_directory, _object_directory
from fraud_buster.storage.mounts import resolve_root

MAX_SUPPLEMENT_BYTES = 10 * 1024**2

class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    @model_validator(mode='after')
    def text(self):
        for value in self.__dict__.values():
            if isinstance(value,str) and not value.strip():
                raise ValueError('Record text is required')
        return self

class Scope(Strict):
    dataset: str = Field(min_length=1,max_length=256)
    program: str = Field(min_length=1,max_length=256)
    provider_role: str = Field(min_length=1,max_length=256)
    cohort: str = Field(min_length=1,max_length=256)

class CreateEvidenceRequest(Strict):
    question: str = Field(min_length=1,max_length=2000)
    records: str = Field(min_length=1,max_length=4000)
    owner: str = Field(min_length=1,max_length=256)
    due_date: str | None = None

    @field_validator('due_date')
    @classmethod
    def due(cls,value):
        if value is not None and date.fromisoformat(value).isoformat()!=value:
            raise ValueError('Due date must be an ISO date')
        return value

class UpdateEvidenceRequest(CreateEvidenceRequest):
    request_id: str
    question: str | None = Field(default=None,min_length=1,max_length=2000)
    records: str | None = Field(default=None,min_length=1,max_length=4000)
    owner: str | None = Field(default=None,min_length=1,max_length=256)
    status: Literal['draft','requested','received','unavailable','resolved'] | None = None
    response_ids: list[str] = Field(default_factory=list,max_length=100)
    outcome_reason: str | None = Field(default=None,min_length=1,max_length=4000)

    @field_validator('request_id')
    @classmethod
    def identity(cls,value):
        if str(UUID(value))!=value:raise ValueError('Invalid request ID')
        return value

    @model_validator(mode='after')
    def supplied(self):
        if any(getattr(self,key) is None for key in self.model_fields_set-{'due_date'}):
            raise ValueError('Request fields cannot be cleared')
        if len(set(self.response_ids))!=len(self.response_ids) or any(not re.fullmatch('[0-9a-f]{64}',v) for v in self.response_ids):
            raise ValueError('Invalid response IDs')
        return self

class ApplicabilityScope(Strict):
    npi: str | None = Field(pattern=r'^[12][0-9]{9}$')
    provider_role: str | None = Field(min_length=1,max_length=256)
    program: str | None = Field(min_length=1,max_length=256)
    state: str | None = Field(pattern=r'^[A-Z]{2}$')
    service: str | None = Field(min_length=1,max_length=256)
    observation_start: str | None
    observation_end: str | None

    @model_validator(mode='after')
    def interval(self):
        for value in (self.observation_start,self.observation_end):
            if value is not None and date.fromisoformat(value).isoformat()!=value:raise ValueError('Invalid observation date')
        if self.observation_end and (not self.observation_start or self.observation_end<self.observation_start):raise ValueError('Invalid observation interval')
        return self

class SupplementMetadata(Strict):
    filename: str = Field(min_length=1,max_length=160)
    media_type: str = Field(min_length=1,max_length=128,pattern=r'^[a-zA-Z0-9!#$&^_.+-]+/[a-zA-Z0-9!#$&^_.+-]+$')
    title: str = Field(min_length=1,max_length=256)
    source_url: str | None = Field(default=None,max_length=2000)
    publisher: str | None = Field(max_length=256)
    retrieved_at: str
    applicability_scope: ApplicabilityScope
    conflicts: list[str] = Field(max_length=20)
    observed_at: str | None
    known_at: str | None
    effective_start: str | None = None
    effective_end: str | None = None
    applicability: str = Field(min_length=1,max_length=4000)
    required_scopes: list[Scope] = Field(min_length=1,max_length=32)

    @model_validator(mode='after')
    def provenance(self):
        if self.filename in {'.','..'} or any(c in self.filename for c in '/\\\r\n\x00') or any(ord(c)<32 or ord(c)==127 for c in self.filename):
            raise ValueError('Filename must be a canonical basename')
        if self.source_url:
            url=urlsplit(self.source_url)
            if url.scheme not in {'http','https'} or not url.hostname or url.username or url.password or any(c.isspace() for c in self.source_url):
                raise ValueError('Source URL must be HTTP(S) metadata')
        for value in (self.observed_at,self.known_at,self.retrieved_at,self.effective_start,self.effective_end):
            if value is not None and date.fromisoformat(value).isoformat()!=value:raise ValueError('Source dates must be ISO dates')
        if self.effective_end and (not self.effective_start or self.effective_end<self.effective_start):
            raise ValueError('Effective interval is reversed or missing its start')
        if any(not text.strip() or len(text)>2000 for text in self.conflicts):raise ValueError('Invalid conflict text')
        if len({canonical_id('scope',s.model_dump()) for s in self.required_scopes})!=len(self.required_scopes):
            raise ValueError('Duplicate required scope')
        return self

class AttachSupplement(SupplementMetadata):
    expected_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')
    content_base64: str = Field(min_length=1,max_length=4*((MAX_SUPPLEMENT_BYTES+2)//3))


def supplement_limit(settings=None):
    value=(settings or {}).get('supplement_max_bytes',MAX_SUPPLEMENT_BYTES)
    if type(value) is not int or not 1<=value<=MAX_SUPPLEMENT_BYTES:raise ValueError('Invalid supplemental byte limit')
    return value


def material_records(case):
    """Exclude owner/due scheduling; omit absent keys for legacy basis hashes."""
    result={}
    if case.get('evidence_requests'):
        result['evidence_requests']=[{k:r[k] for k in ('request_id','question','records','status','response_ids','outcome_reason')} for r in case['evidence_requests']]
    if case.get('supplements'):result['supplements']=case['supplements']
    return result


def supplement_bytes(item):
    """Validate metadata and read once from no-follow descriptors with a hard cap."""
    try:
        manifest=ArtifactManifest.model_validate(item['artifact'])
        if manifest.bytes>MAX_SUPPLEMENT_BYTES:raise ValueError('Oversized record')
        metadata={k:item[k] for k in SupplementMetadata.model_fields}
        SupplementMetadata.model_validate(metadata)
        pinned={k:v for k,v in item.items() if k!='supplement_id'}
        if item['qualification']!='provisional' or canonical_id('case_supplement',pinned)!=item['supplement_id']:
            raise ValueError('Pinned metadata changed')
        expected=Path(manifest.root)/'objects'/'sha256'/manifest.sha256[:2]/manifest.sha256
        if manifest.uri!=expected.as_uri():raise ValueError('Invalid object location')
        with _root_directory(resolve_root(manifest.root)) as (_,root), _object_directory(root,manifest.sha256,False) as directory:
            fd=os.open(manifest.sha256,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
            try:
                info=os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_size!=manifest.bytes:raise ValueError('Record size changed')
                content=bytearray()
                while chunk:=os.read(fd,min(1024**2,manifest.bytes+1-len(content))):
                    content.extend(chunk)
                    if len(content)>manifest.bytes:raise ValueError('Record size changed')
                if len(content)!=manifest.bytes or hashlib.sha256(content).hexdigest()!=manifest.sha256:raise ValueError('Record digest changed')
                return bytes(content)
            finally:os.close(fd)
    except (KeyError,TypeError,OSError,ValueError):
        raise IntegrityFailure('Supplemental record is unavailable or corrupt') from None


def verify_supplements(case):
    try:
        for item in case.get('supplements',[]):supplement_bytes(item)
        return True
    except IntegrityFailure:return False


def _responses(case,identities):
    attached={s['supplement_id']:s for s in case.get('supplements',[])}
    for identity in identities:
        if identity not in attached:raise ValueError('Response is not attached to this case')
        supplement_bytes(attached[identity])


def apply_record_command(case,person,kind,params,settings=None):
    before=deepcopy(material_records(case))
    if kind=='create_evidence_request':
        data=CreateEvidenceRequest.model_validate(params).model_dump()
        case.setdefault('evidence_requests',[]).append(data|dict(request_id=str(uuid4()),created_at=datetime.now(timezone.utc).isoformat(),created_by=person.sub,status='draft',response_ids=[],outcome_reason=None))
    elif kind=='update_evidence_request':
        data=UpdateEvidenceRequest.model_validate(params).model_dump(exclude_unset=True)
        found=next((r for r in case.get('evidence_requests',[]) if r['request_id']==data['request_id']),None)
        if found is None:raise ValueError('Request is not attached to this case')
        updated=found|data;old=found['status'];status=updated['status']
        flow={'draft':{'requested','unavailable'},'requested':{'received','unavailable'},'received':{'resolved','unavailable'},'unavailable':{'requested'},'resolved':{'requested'}}
        if old!=status and status not in flow[old]:raise ValueError('Invalid evidence request transition')
        if old!=status and (status in {'resolved','unavailable'} or old=='resolved') and not data.get('outcome_reason'):
            raise ValueError('An explicit outcome reason is required')
        _responses(case,updated['response_ids'])
        if status in {'received','resolved'} and not updated['response_ids']:raise ValueError('A received response is required')
        if updated==found:raise ValueError('Request update has no changes')
        found.update(updated)
    else:
        data=AttachSupplement.model_validate(params).model_dump()
        limit=supplement_limit(settings)
        if len(data['content_base64'])>4*((limit+2)//3):raise ValueError('Supplement exceeds byte limit')
        try:content=base64.b64decode(data.pop('content_base64'),validate=True)
        except (ValueError,binascii.Error):raise ValueError('Invalid supplemental encoding') from None
        if not content or len(content)>limit:raise ValueError('Supplement exceeds byte limit')
        digest=data.pop('expected_sha256')
        if hashlib.sha256(content).hexdigest()!=digest:raise ValueError('Supplement SHA-256 differs')
        for scope in data['required_scopes']:person.require_scope(scope)
        if not settings or 'artifact_root' not in settings:raise ValueError('Trusted supplemental storage is unavailable')
        root=Path(settings['artifact_root'])
        # Every request field, scope and digest is admitted before any CAS write.
        with NamedTemporaryFile(prefix='supplement-',dir=root) as staged:
            staged.write(content);staged.flush()
            artifact=commit_artifact(Path(staged.name),root,digest)
        pinned=data|dict(artifact=artifact,qualification='provisional',attached_by=person.sub)
        item=pinned|dict(supplement_id=canonical_id('case_supplement',pinned))
        if item['supplement_id'] in {s['supplement_id'] for s in case.get('supplements',[])}:raise IdempotencyConflict('Supplement is already attached')
        case.setdefault('supplements',[]).append(item)
    return before!=material_records(case)
