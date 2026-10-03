"""Strict pinned input and runtime schemas shared by feature execution."""
from typing import Annotated
from uuid import UUID
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from fiscal_sentry.contracts.identity import input_fingerprint
from fiscal_sentry.quality.contracts import Hash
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
            path=Path(getattr(self,name))
            if not path.is_absolute() or not path.is_dir() or path.is_symlink():
                raise ValueError('Runtime roots must be existing absolute nonsymlink directories')
        return self


class CountInput(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    contract_version: Annotated[StrictInt,Field(ge=1,le=1)]
    facts: ArtifactManifest
    quality_policy: dict[str,object]
    ledger: dict[str,object]
    capability: dict[str,object]
    foundation_checks: dict[str,str]
