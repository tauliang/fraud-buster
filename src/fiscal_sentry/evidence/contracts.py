"""Strict local evidence inputs and self-hash-free completion payloads."""
from typing import Annotated, Literal
from pydantic import Field, StrictInt, field_validator

from fiscal_sentry.curation.common import NormalizationPolicy
from fiscal_sentry.detection.contracts import Candidate, Hash, Scope, StrictContract
from fiscal_sentry.detection.batch import BatchContext
from fiscal_sentry.features.contracts import CountInput
from fiscal_sentry.ingestion.contracts import Adapter
from fiscal_sentry.storage.artifacts import ArtifactManifest


class SourceEvidence(StrictContract):
    revision_id: Hash
    artifact: ArtifactManifest
    adapter: Adapter
    normalization_policy: NormalizationPolicy


class EvidenceContext(StrictContract):
    feature_manifest: dict[str,object]
    batch_context: BatchContext
    count_input: CountInput
    sources: list[SourceEvidence]
    artifact_root: str
    build_root: str
    preview_limit: Annotated[StrictInt,Field(ge=0,le=1000)]=1000


class BundleFile(StrictContract):
    path: str
    artifact: ArtifactManifest
    schema_version: str
    rows: Annotated[StrictInt,Field(ge=0)] | None
    truncated: bool

    @field_validator('path')
    @classmethod
    def relative(cls,value):
        from pathlib import PurePosixPath
        path=PurePosixPath(value)
        if path.is_absolute() or '..' in path.parts or not value or str(path)!=value:
            raise ValueError('Bundle file must have a canonical relative path')
        return value


class BundlePayload(StrictContract):
    contract_version: Literal[1]=1
    state: Literal['complete']='complete'
    signal_id: Hash
    feature_snapshot_id: Hash
    scope: Scope
    candidate: Candidate
    preview_limit: Annotated[StrictInt,Field(ge=0,le=1000)]
    files: list[BundleFile]
    retention_dependencies: list[ArtifactManifest]


class BundleManifest(BundlePayload):
    bundle_id: Hash
    manifest_artifact: ArtifactManifest
