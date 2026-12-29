"""Closed stage envelopes; processing success is separate from investigative success."""
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.storage.artifacts import ArtifactManifest

Hash=Annotated[str,Field(pattern=r'^[0-9a-f]{64}$')]
Count=Annotated[StrictInt,Field(ge=0)]
Positive=Annotated[StrictInt,Field(gt=0)]
class Closed(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)

class Source(Closed):
    key: Literal['hcpcs','ndc','enrollment','revoked']
    filename: str
    sha256: Hash
    bytes: Positive
    rows: Positive
    @field_validator('filename')
    @classmethod
    def relative(cls,value):
        if not value or PurePosixPath(value).is_absolute() or '..' in PurePosixPath(value).parts or '\\' in value or ':' in value:
            raise ValueError('Source filename must be relative')
        return value

class Reference(Closed):
    kind: Literal['family','identity','exclusion','case','organization']
    filename: str
    sha256: Hash
    known_at: str
    source_url: str | None=None
    _path=field_validator('filename')(Source.relative.__func__)
    @field_validator('known_at')
    @classmethod
    def iso(cls,value):
        if date.fromisoformat(value).isoformat()!=value:raise ValueError('Expected ISO date')
        return value

class InvestigationConfig(Closed):
    # Version 2 opts into restartable graph execution. V1 hashes and caps stay frozen.
    version: Literal[1, 2]=1
    as_of: str
    transform_commit: Annotated[str,Field(pattern=r'^[0-9a-f]{40}$')]
    dependency_lock_hash: Hash
    sources: Annotated[list[Source],Field(min_length=1)]
    references: Annotated[list[Reference],Field(min_length=1)]
    seed: Annotated[StrictInt,Field(ge=0,le=2**32-1)]=77
    start_month: str='2018-01'
    end_month: str='2024-12'
    training_end: str='2020-12'
    validation_end: str='2021-12'
    test_end: str='2023-12'
    buckets: Annotated[StrictInt,Field(ge=1,le=256)]=256
    max_partition_rows: Positive=1000000
    max_training_rows: Annotated[StrictInt,Field(ge=100,le=20000)]=20000
    min_training_providers: Annotated[StrictInt,Field(ge=100)]=100
    score_batch_rows: Annotated[StrictInt,Field(gt=0,le=50000)]=50000
    feature_limit: Annotated[StrictInt,Field(gt=0,le=24)]=24
    max_similarity_rows: Annotated[StrictInt,Field(gt=0,le=20000)]=20000
    max_graph_nodes: Annotated[StrictInt,Field(gt=0,le=10000)]=10000
    max_graph_edges: Annotated[StrictInt,Field(gt=0,le=100000)]=100000
    seed_budget: Annotated[StrictInt,Field(gt=0,le=250)]=250
    @field_validator('as_of')
    @classmethod
    def iso(cls,value):return Reference.iso(value)
    @model_validator(mode='after')
    def chronology(self):
        from fraud_buster.detection.growth import month_index
        values=[month_index(getattr(self,k)) for k in ('start_month','training_end','validation_end','test_end','end_month')]
        if not all(a<b for a,b in zip(values,values[1:])):raise ValueError('Invalid temporal split')
        if len({s.key for s in self.sources})!=len(self.sources):raise ValueError('Duplicate source key')
        return self

class Settings(Closed):
    raw_root: str
    build_root: str
    artifact_root: str
    reference_root: str | None=None
    threads: Annotated[StrictInt,Field(gt=0,le=4)]=4
    memory_mb: Annotated[StrictInt,Field(gt=0,le=2048)]=2048
    spill_mb: Annotated[StrictInt,Field(gt=0,le=20480)]=20480
    timeout_seconds: Annotated[StrictInt,Field(gt=0,le=14400)]=14400
    @model_validator(mode='after')
    def roots(self):
        paths=[]
        for name in ('raw_root','build_root','artifact_root'):
            p=Path(getattr(self,name))
            if not p.is_absolute() or not p.is_dir() or p.is_symlink() or p.resolve()!=p:raise ValueError('Canonical existing roots required')
            paths.append(p)
        if any(a.is_relative_to(b) or b.is_relative_to(a) for i,a in enumerate(paths) for b in paths[i+1:]):
            raise ValueError('Investigation roots must be disjoint')
        if self.reference_root:
            p=Path(self.reference_root)
            if not p.is_absolute() or not p.is_dir() or p.is_symlink() or p.resolve()!=p:raise ValueError('Invalid reference root')
        return self

class Coverage(Closed):
    input_rows: Count=0
    selected_rows: Count=0
    primary_exclusions: dict[str,Count]=Field(default_factory=dict)
    reference_unknown_rows: Count=0
    expected_partitions: Count=0
    completed_partitions: Count=0
    failed_partitions: Count=0
    eligible_observations: Count=0
    scored_observations: Count=0
    not_evaluable_observations: Count=0
    unselected_observations: Count=0
    scope: str='declared_population'
    metrics: dict[str,float|int]=Field(default_factory=dict)

# Each table is an immutable artifact, never a caller-supplied in-memory population.
class ProtocolPayload(Closed):config: InvestigationConfig
class QualifiedPayload(Closed):
    typed_partitions: list[ArtifactManifest]
    row_sets: list[ArtifactManifest]
    duplicate_groups: list[ArtifactManifest]
class ReferencePayload(Closed):
    identity_facts: list[ArtifactManifest]
    interval_facts: list[ArtifactManifest]
    case_benchmark: list[ArtifactManifest]
    family_mapping: list[ArtifactManifest]
class FeaturePayload(Closed):
    feature_partitions: list[ArtifactManifest]
    edge_partitions: list[ArtifactManifest]
    rule_candidates: list[ArtifactManifest]
class ScorePayload(Closed):
    model_artifacts: list[ArtifactManifest]
    score_partitions: list[ArtifactManifest]
    selection: list[ArtifactManifest]
class SimilarityPayload(Closed):memberships: list[ArtifactManifest]
class CommunityPayload(Closed):
    graphs: list[ArtifactManifest]
    memberships: list[ArtifactManifest]
    stability: list[ArtifactManifest]
class AssessmentPayload(Closed):
    clusters: list[ArtifactManifest]
    member_assessments: list[ArtifactManifest]
class EvaluationPayload(Closed):
    metrics: list[ArtifactManifest]
    promotion: list[ArtifactManifest]
class PackagePayload(Closed):
    bundles: list[ArtifactManifest]
    retention_dependencies: list[ArtifactManifest]
class PublishedPayload(Closed):cluster_snapshot_ids: list[Hash]
class CampaignPayload(Closed):
    stage_manifests: list[ArtifactManifest]
    findings: list[ArtifactManifest]
PAYLOADS=dict(protocol=ProtocolPayload,qualified=QualifiedPayload,references=ReferencePayload,
              features=FeaturePayload,scores=ScorePayload,similarity=SimilarityPayload,
              communities=CommunityPayload,assessments=AssessmentPayload,evaluation=EvaluationPayload,
              packages=PackagePayload,published=PublishedPayload,campaign=CampaignPayload)

class InvestigationManifest(Closed):
    contract_version: Literal[1]=1
    stage: str
    state: Literal['complete','blocked','failed']
    manifest_id: Hash
    input_ids: list[Hash]
    config_hash: Hash
    transform_commit: str
    dependency_lock_hash: Hash
    as_of: str
    artifacts: list[ArtifactManifest]
    coverage: Coverage
    reasons: list[str]
    payload: dict[str,object] | None
    @model_validator(mode='after')
    def validate_stage(self):
        if self.stage not in PAYLOADS:raise ValueError('Unknown investigation stage')
        if self.state=='complete':
            if self.payload is None:raise ValueError('Complete stage needs payload')
            parsed=PAYLOADS[self.stage].model_validate(self.payload).model_dump(mode='json')
            if parsed!=self.payload:raise ValueError('Stage payload is not canonical')
            c=self.coverage
            if c.failed_partitions or c.completed_partitions!=c.expected_partitions:raise ValueError('Incomplete partition population')
            if self.stage=='qualified' and c.input_rows!=c.selected_rows+sum(c.primary_exclusions.values()):raise ValueError('Population does not conserve rows')
        elif self.payload is not None or not self.reasons:raise ValueError('Blocked/failed results require reasons and no publishable payload')
        data=self.model_dump(exclude={'manifest_id'})
        if self.manifest_id!=canonical_id('investigation_manifest',data):raise ValueError('Investigation manifest integrity differs')
        return self

def validate_manifest(value):return InvestigationManifest.model_validate(value).model_dump(mode='json')

def make_manifest(stage,protocol,payload,coverage=None,*,inputs=(),state='complete',reasons=(),artifacts=()):
    cfg=protocol['payload']['config'] if protocol.get('stage')=='protocol' else protocol
    if payload is not None:payload=PAYLOADS[stage].model_validate(payload).model_dump(mode='json')
    data=dict(contract_version=1,stage=stage,state=state,input_ids=sorted(set(inputs)),
              config_hash=canonical_id('investigation_config',cfg),transform_commit=cfg['transform_commit'],
              dependency_lock_hash=cfg['dependency_lock_hash'],as_of=cfg['as_of'],artifacts=list(artifacts),
              coverage=Coverage.model_validate(coverage or {}).model_dump(),reasons=list(reasons),payload=payload)
    return validate_manifest(data|{'manifest_id':canonical_id('investigation_manifest',data)})
