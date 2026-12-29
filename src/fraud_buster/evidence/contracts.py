"""Strict local evidence inputs and self-hash-free completion payloads."""
from typing import Annotated, Literal
from pydantic import Field, StrictInt, field_validator, model_serializer

from fraud_buster.curation.common import NormalizationPolicy
from fraud_buster.detection.contracts import Candidate, Hash, Scope, StrictContract
from fraud_buster.detection.batch import BatchContext
from fraud_buster.features.contracts import CountInput
from fraud_buster.ingestion.contracts import Adapter
from fraud_buster.storage.artifacts import ArtifactManifest


class SourceEvidence(StrictContract):
    revision_id: Hash
    artifact: ArtifactManifest
    adapter: Adapter
    normalization_policy: NormalizationPolicy
    projection_origin: ArtifactManifest | None = None

    @model_serializer(mode='wrap')
    def serialize(self, handler):
        result = handler(self)
        # Preserve the frozen source contract for existing, unprojected bundles.
        if result.get('projection_origin') is None:
            result.pop('projection_origin', None)
        return result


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
