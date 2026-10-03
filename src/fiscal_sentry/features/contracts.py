"""Strict pinned input and runtime schemas shared by feature execution."""
from typing import Annotated, Literal
from uuid import UUID
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from fiscal_sentry.contracts.identity import canonical_id, input_fingerprint
from fiscal_sentry.quality.contracts import Capability, Hash, QualityPolicy, Scope, Text
from fiscal_sentry.quality.validation import validate_ledger
from fiscal_sentry.storage.artifacts import ArtifactManifest


class Limits(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    threads: Annotated[StrictInt,Field(ge=1,le=4)]=4
    memory_mb: Annotated[StrictInt,Field(ge=64)]
    spill_mb: Annotated[StrictInt,Field(ge=1)]
    timeout_seconds: Annotated[StrictInt,Field(ge=1,le=3600)]


class RunContext(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    run_id: str
    attempt: Annotated[StrictInt,Field(ge=1)]
    fingerprint: Hash
    snapshot_id: Hash
    revision_ids: list[Hash]
    reference_ids: list[Hash]
    transform_commit: Annotated[str,Field(pattern=r'^[0-9a-f]{40}$')]
    policy_hashes: list[Hash]
    config_hashes: list[Hash]
    dependency_lock_hash: Hash
    runtime_version: Annotated[str,Field(min_length=1)]
    input_ids: list[Hash]
    build_root: str
    artifact_root: str
    resource_limits: Limits
    owner_token: str
    owned_attempt: bool=False

    def semantic_inputs(self):
        return self.model_dump(include={'revision_ids','reference_ids','transform_commit','policy_hashes',
            'config_hashes','dependency_lock_hash','runtime_version','input_ids'})

    @model_validator(mode='after')
    def pinned(self):
        UUID(self.run_id)
        UUID(self.owner_token)
        for name in ('revision_ids','reference_ids','policy_hashes','config_hashes','input_ids'):
            values=getattr(self,name)
            if len(set(values))!=len(values) or (name!='reference_ids' and not values):
                raise ValueError('Pinned identities must be nonempty distinct sets')
            setattr(self,name,sorted(values))
        if input_fingerprint(self.semantic_inputs())!=self.fingerprint or self.snapshot_id!=self.fingerprint:
            raise ValueError('Context fingerprint/snapshot does not match resolved semantic inputs')
        for name in ('build_root','artifact_root'):
            from fiscal_sentry.storage.mounts import resolve_root
            path=resolve_root(getattr(self,name))
            if not path.is_absolute() or not path.is_dir() or path.is_symlink():
                raise ValueError('Runtime roots must be existing absolute nonsymlink directories')
        return self


class Coverage(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    input_rows: Annotated[StrictInt,Field(ge=0)]
    selected_rows: Annotated[StrictInt,Field(ge=0)]
    primary_exclusions: dict[str,Annotated[StrictInt,Field(ge=0)]]
    denominator: Literal['original_source_rows']
    suppressed_absence: Literal['unknown']


class CapabilityRecord(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    contract_version: Annotated[StrictInt,Field(ge=1,le=1)]
    kind: Literal['capability_result']
    capability: Capability
    status: Literal['available','exploratory','blocked']
    reasons: list[Text]
    scope: Scope
    scope_hash: Hash
    cohort_hash: Hash
    ledger_id: Hash
    policy_hash: Hash
    policy_basis: dict[str,object]
    coverage: Coverage
    decision_id: Hash

    @model_validator(mode='after')
    def sealed(self):
        payload=self.model_dump()
        identity=payload.pop('decision_id')
        if identity!=canonical_id('capability_result',payload):
            raise ValueError('Capability record identity does not match its payload')
        return self


class CountInput(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    contract_version: Annotated[StrictInt,Field(ge=1,le=1)]
    facts: ArtifactManifest
    quality_policy: dict[str,object]
    ledger: dict[str,object]
    capability: CapabilityRecord
    foundation_checks: dict[str,str]


    @model_validator(mode='after')
    def quality_contract(self):
        QualityPolicy.model_validate(self.quality_policy)
        try:
            validate_ledger(self.ledger)
        except (KeyError,TypeError,AttributeError) as exc:
            raise ValueError('Malformed quality ledger contract') from exc
        return self
