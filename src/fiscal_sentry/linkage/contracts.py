"""Strict, bounded, dated evidence contracts; no inferred source identifiers."""
from datetime import date
import hashlib
import json
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_json
from fiscal_sentry.quality.contracts import Scope
from fiscal_sentry.storage.artifacts import ArtifactManifest, verify_artifact
from fiscal_sentry.storage.mounts import artifact_path

Hash=Annotated[str,Field(pattern=r'^[0-9a-f]{64}$')]
Text=Annotated[str,Field(min_length=1,max_length=256)]
Version=Annotated[StrictInt,Field(ge=1,le=1)]

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)


def day(value):
    parsed=date.fromisoformat(value)
    if parsed.isoformat()!=value: raise ValueError('Exact ISO observation date required')
    return parsed


def read_evidence(value):
    manifest=ArtifactManifest.model_validate(value)
    if manifest.bytes>1024**2 or not verify_artifact(manifest.model_dump()):
        raise IntegrityFailure('Link evidence is unavailable or exceeds its byte limit')
    data=artifact_path(manifest.model_dump()).read_bytes()
    if len(data)!=manifest.bytes or hashlib.sha256(data).hexdigest()!=manifest.sha256:
        raise IntegrityFailure('Link evidence changed during read')
    return json.loads(data)


class Observation(Strict):
    record_id: Hash
    source_revision_id: Hash
    scope: Scope
    observed_at: str
    activation: Literal['fixture','live']
    npi_raw: Annotated[str,Field(max_length=128)] | None
    name: Text | None
    address: Text | None
    independent_attributes: dict[Text,Text]
    evidence: ArtifactManifest

    @model_validator(mode='after')
    def validate_observation(self):
        day(self.observed_at)
        if self.source_revision_id not in self.scope.revision_ids or len(self.independent_attributes)>8:
            raise ValueError('Invalid observation revision or attribute budget')
        return self


class ResolveConfig(Strict):
    contract_version: Version
    activation: Literal['fixture','live']
    scope: Scope
    as_of: str
    policy_version: Text
    max_records: Annotated[StrictInt,Field(ge=1,le=1000)]
    max_pairs: Annotated[StrictInt,Field(ge=1,le=5000)]

    @model_validator(mode='after')
    def validate_date(self):
        day(self.as_of)
        return self


def verified_observation(row):
    item=Observation.model_validate(row)
    if canonical_json(read_evidence(item.evidence.model_dump()))!=canonical_json(item.model_dump(exclude={'evidence'})):
        raise IntegrityFailure('Observation differs from its frozen evidence')
    return item
