"""Trusted operator qualification; never an analyst-controlled approval boundary."""
import json
from decimal import Decimal,InvalidOperation
from typing import Literal,Annotated
from pydantic import AwareDatetime,BaseModel,ConfigDict,field_validator,StrictInt,Field
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.quality.contracts import Scope,Hash,Text
from fiscal_sentry.storage.artifacts import ArtifactManifest,verify_artifact
from fiscal_sentry.storage.mounts import artifact_path


class Comparison(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    method: Literal['exposure_only','approved_unit_rate']
    unit_rate: Annotated[str,Field(max_length=4096)] | None=None
    rate_basis: Text | None=None

    @field_validator('unit_rate')
    @classmethod
    def finite_rate(cls,value):
        if value is not None:
            try:rate=Decimal(value)
            except InvalidOperation:raise ValueError('Rate must be a decimal string') from None
            if not rate.is_finite() or not 0<rate<Decimal('1e36') or rate.as_tuple().exponent < -1024:raise ValueError('Rate must be finite and positive')
        return value


class MonetaryPolicy(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    contract_version: Annotated[StrictInt,Field(ge=1,le=1)]
    version: Text
    scope: Scope
    activation: Literal['fixture','live']
    code: Text | None=None
    source_interpretation: Text | None=None
    currency: Literal['USD'] | None=None
    units: Text | None=None
    payer: Text | None=None
    state: Text | None=None
    service_context: Text | None=None
    adjustment_treatment: Literal['retain_signed','trim_extremes'] | None=None
    unresolved_value_handling: Literal['exclude_and_disclose'] | None=None
    denominator: Text | None=None
    comparison: Comparison | None=None


class PolicyEvidence(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    as_of: AwareDatetime | None=None
    approval: ArtifactManifest | None=None
    methodology: ArtifactManifest | None=None
    rate_evidence: ArtifactManifest | None=None


class ApprovalNote(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    contract_version: Annotated[StrictInt,Field(ge=1,le=1)]
    kind: Literal['monetary_policy_approval']
    policy_hash: Hash
    scope_hash: Hash
    methodology_sha256: Hash
    rate_evidence_sha256: Hash | None
    reviewer: Text
    authority: Literal['monetary_policy_reviewer']
    activation: Literal['fixture','live']
    approved_at: AwareDatetime
    expires_at: AwareDatetime


def read_record(artifact):
    """Only bounded, verified content-addressed operator records are read."""
    if artifact is None or artifact['bytes']>1024**2 or not verify_artifact(artifact):return None
    try:
        value=json.loads(artifact_path(artifact).read_bytes())
        return value if isinstance(value,dict) else None
    except (OSError,ValueError):return None


def qualify_monetary_policy(policy:dict[str,object],evidence:dict[str,object])->dict[str,object]:
    model=MonetaryPolicy.model_validate(policy)
    proof=PolicyEvidence.model_validate_json(canonical_json(evidence))
    data=model.model_dump();policy_hash=canonical_id('monetary_policy',data)
    scope_hash=canonical_id('quality_scope',data['scope']);reasons=[]
    for field in ('code','source_interpretation','currency','units','payer','state','service_context','denominator','comparison'):
        if data[field] is None:reasons.append(field+'_unavailable')
    if model.scope.dataset not in ('hcpcs','ndc'):reasons.append('unsupported_monetary_dataset')
    if model.adjustment_treatment!='retain_signed':reasons.append('signed_adjustments_not_preserved')
    if model.unresolved_value_handling!='exclude_and_disclose':reasons.append('unresolved_value_policy_unavailable')
    if model.comparison and model.comparison.method=='approved_unit_rate' and (model.comparison.unit_rate is None or model.comparison.rate_basis is None):reasons.append('approved_rate_unavailable')
    if model.comparison and model.comparison.method=='exposure_only' and model.comparison.unit_rate is not None:reasons.append('unexpected_rate_for_exposure')
    supporting={'methodology':proof.methodology}
    if model.comparison and model.comparison.method=='approved_unit_rate':supporting['rate_evidence']=proof.rate_evidence
    for name,artifact in supporting.items():
        record=read_record(artifact.model_dump() if artifact else None)
        if record is None:reasons.append(name+'_unavailable')
        elif any(record.get(k)!=v for k,v in {'policy_hash':policy_hash,'scope_hash':scope_hash,'activation':model.activation}.items()):reasons.append(name+'_mismatch')
        elif name=='rate_evidence' and (record.get('unit_rate')!=model.comparison.unit_rate or record.get('units')!=model.units):reasons.append('rate_evidence_mismatch')
    approval=read_record(proof.approval.model_dump() if proof.approval else None)
    if approval is None:reasons.append('approval_unavailable')
    else:
        try:
            note=ApprovalNote.model_validate_json(canonical_json(approval))
            if (note.policy_hash!=policy_hash or note.scope_hash!=scope_hash or note.activation!=model.activation
                    or proof.methodology is None or note.methodology_sha256!=proof.methodology.sha256
                    or note.rate_evidence_sha256!=(proof.rate_evidence.sha256 if proof.rate_evidence else None)):reasons.append('approval_mismatch')
            if proof.as_of is None:reasons.append('approval_time_unavailable')
            elif not note.approved_at<=proof.as_of<note.expires_at:reasons.append('approval_expired_or_not_yet_valid')
        except ValueError:reasons.append('approval_invalid')
    payload={'contract_version':1,'kind':'monetary_qualification','status':'blocked' if reasons else 'available',
        'reasons':sorted(set(reasons)),'approved_version':None if reasons else model.version,'scope':data['scope'],
        'activation':model.activation,'policy_hash':policy_hash,'scope_hash':scope_hash,'policy':data,
        'evidence':json.loads(canonical_json(evidence))}
    return payload|{'qualification_id':canonical_id('monetary_qualification',payload)}
