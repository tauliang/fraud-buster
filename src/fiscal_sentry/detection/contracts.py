"""Versioned R001 configuration, evaluation and candidate contracts."""
from typing import Annotated, Literal
from fractions import Fraction

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from fiscal_sentry.quality.contracts import Hash, Scope, Text
from fiscal_sentry.storage.artifacts import ArtifactManifest
from fiscal_sentry.curation.common import npi

Commit=Annotated[str,Field(pattern=r'^[0-9a-f]{40}$')]
Month=Annotated[str,Field(pattern=r'^[0-9]{4}-(0[1-9]|1[0-2])$')]
Nonnegative=Annotated[StrictInt,Field(ge=0)]
Outcome=Literal['completed_with_signals','completed_without_signals','not_evaluable','blocked','failed']


class StrictContract(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)


class R001Config(StrictContract):
    implementation_commit: Commit
    baseline_months: Literal[6]=6
    scoring_months: Literal[3]=3
    ratio_multiplier: Annotated[str,Field(pattern=r'^(0|[1-9][0-9]*)(\.[0-9]+)?$',max_length=64)]='4'
    minimum_lines: Nonnegative=100
    display_decimal_places: Annotated[StrictInt,Field(ge=0,le=12)]=6
    subject_role: Literal['billing']='billing'
    dataset: Literal['hcpcs']='hcpcs'
    feature_contract: Literal['hcpcs-monthly-v1']='hcpcs-monthly-v1'
    required_capabilities: list[Literal['count_history']]=['count_history']
    evaluation_unit: Literal['subject/code/end-month']='subject/code/end-month'
    missingness_behavior: Literal['all_nine_calendar_months_required']='all_nine_calendar_months_required'

    @field_validator('ratio_multiplier')
    @classmethod
    def exact_positive(cls,value):
        if Fraction(value)<=0:
            raise ValueError('Ratio threshold must be positive')
        return value.rstrip('0').rstrip('.') if '.' in value else value

    @field_validator('required_capabilities')
    @classmethod
    def count_only(cls,value):
        if value!=['count_history']:
            raise ValueError('R001 requires the count capability exactly once')
        return value


class ExactValue(StrictContract):
    numerator: Nonnegative
    denominator: Annotated[StrictInt,Field(gt=0)]
    display: str


class Evaluation(StrictContract):
    contract_version: Literal[1]=1
    rule_id: Literal['R001']='R001'
    rule_hash: Hash
    config_hash: Hash
    end_month: Month
    outcome: Outcome
    reasons: list[Text]
    baseline_months: list[Month]
    scoring_months: list[Month]
    baseline_counts: list[Nonnegative | None]
    scoring_counts: list[Nonnegative | None]
    missing_months: list[Month]
    baseline_median: ExactValue | None
    scoring_ratios: list[ExactValue]
    trigger: dict[str,object]
    priority_factors: dict[str,object]


class Subject(StrictContract):
    role: Literal['billing']
    npi: str
    code_system: Literal['HCPCS']
    code: Annotated[str,Field(pattern=r'^[A-Z0-9]{5}$')]
    program: Literal['Medicaid']

    @field_validator('npi')
    @classmethod
    def usable(cls,value):
        normalized,status=npi(value)
        if status!='structurally_valid' or value!=normalized:
            raise ValueError('Candidate subject must be a canonical usable billing NPI')
        return value


class EvidenceRows(StrictContract):
    lineage_artifact: ArtifactManifest
    feature_ids: list[Hash]
    rows: Nonnegative
    row_set_hash: Hash
    extraction_policy_version: Literal['r001-window-v1']='r001-window-v1'


class Candidate(StrictContract):
    contract_version: Literal[1]=1
    signal_id: Hash
    lead_family_id: Hash
    rule_id: Literal['R001']='R001'
    rule_version: Literal['1']='1'
    rule_hash: Hash
    config_hash: Hash
    implementation_commit: Commit
    feature_snapshot_id: Hash
    source_revision_ids: list[Hash]
    subject: Subject
    scope: Scope
    start_month: Month
    end_month: Month
    eligibility: Literal['available']='available'
    reason_codes: list[Text]
    trigger: dict[str,object]
    priority_factors: dict[str,object]
    coverage: dict[str,object]
    evidence_rows: EvidenceRows
    preliminary_months: list[Month]
    benign_explanations: list[Text]
    additional_evidence_needed: list[Text]
    publication_state: Literal['unpublished']='unpublished'


class BatchProvenance(StrictContract):
    rule_id: Literal['R001']
    rule_version: Literal['1']
    rule_hash: Hash
    config_hash: Hash
    implementation_commit: Commit
    evaluation_unit: Literal['subject/code/end-month']
    scope: Scope
    feature_snapshot_id: Hash
    feature_manifest_hash: Hash
    capability_id: Hash
    ledger_id: Hash
    quality_policy_hash: Hash
    capability_policy_hash: Hash
    feature_semantic_inputs: dict[str,object]


class UnitCounts(StrictContract):
    enumerated: Nonnegative
    triggered: Nonnegative
    nontriggered: Nonnegative
    not_evaluable: Nonnegative

    @model_validator(mode='after')
    def conserved(self):
        if self.enumerated!=self.triggered+self.nontriggered+self.not_evaluable:
            raise ValueError('Evaluation unit counts do not conserve the population')
        return self


class BatchEvaluation(StrictContract):
    contract_version: Literal[1]=1
    outcome: Outcome
    reasons: list[str]
    provenance: BatchProvenance | None
    counts: UnitCounts | None
    units: list[dict[str,object]]
    candidates: list[Candidate]
    lead_families: list[dict[str,object]]
    evaluation_id: Hash | None
