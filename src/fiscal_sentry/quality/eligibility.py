"""Capability gates consume trusted worker metrics, never analyst filters."""
from copy import deepcopy
from pydantic import AwareDatetime, BaseModel, ConfigDict

from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.quality.contracts import Capability, Hash, Scope, Text
from fiscal_sentry.quality.validation import validate_ledger
from fiscal_sentry.storage.artifacts import ArtifactManifest, verify_artifact


class Approval(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    reviewer: Text
    justification: Text
    scope_hash: Hash
    policy_version: Text
    expires_at: AwareDatetime
    source_interpretation: Text
    adjustment_treatment: Text
    code_cohort_scope: Text
    denominator: Text
    unresolved_value_handling: Text
    evidence: ArtifactManifest


class DecisionPolicy(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    version: Text
    expected_scope: Scope
    approval: Approval | None=None
    as_of: AwareDatetime | None=None


class Metrics(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    ledger: dict[str,object]
    reference_status: str='unknown'


def evaluate_capability(capability: str, metrics: dict[str, object], policy: dict[str, object]) -> dict[str, object]:
    """An explicit run timestamp is required for time-limited approvals.

    Approval records, their storage roots and as_of come from trusted pipeline
    configuration, not request parameters. Authorization belongs to the later
    API; this interface cannot authenticate a reviewer.
    """
    from pydantic import TypeAdapter
    TypeAdapter(Capability).validate_python(capability,strict=True)
    model=DecisionPolicy.model_validate(policy)
    inputs=Metrics.model_validate(metrics)
    if inputs.reference_status not in ('known','unknown','unavailable'):
        raise ValueError('Reference availability must be explicit')
    ledger=validate_ledger(inputs.ledger)
    reasons=[]
    checks=ledger['checks']
    if ledger['scope']!=model.expected_scope.model_dump():
        reasons.append('scope_mismatch')
    if ledger['capability']!=capability:
        reasons.append('wrong_capability_ledger')
    for check in ('structural','conservation','locators','scope'):
        if checks.get(check)!='passed':
            reasons.append(check+'_check_failed')
    if any(value!='passed' for name,value in checks.items() if name.startswith('upstream:')):
        reasons.append('upstream_check_unavailable_or_failed')
    if not ledger['duplicate_grain_resolved']:
        reasons.append('duplicate_grain_unresolved')
    if ledger['selected_rows']==0:
        reasons.append('no_qualified_rows')
    if capability=='count_history':
        if ledger['scope']['dataset']!='hcpcs':
            reasons.append('unsupported_count_source')
        if checks.get('suppression')=='not_evaluated':
            reasons.append('source_methodology_unavailable')
        elif checks.get('suppression')!='passed':
            reasons.append('source_suppression_check_failed')
    if capability=='monetary_comparison':
        approval=model.approval
        if approval is None:
            reasons.append('approved_policy_unavailable')
        else:
            if approval.scope_hash!=ledger['root_scope_hash']:
                reasons.append('approval_scope_mismatch')
            if approval.policy_version!=model.version:
                reasons.append('approval_version_mismatch')
            if model.as_of is None:
                reasons.append('approval_time_unavailable')
            elif model.as_of>=approval.expires_at:
                reasons.append('approval_expired')
            if not verify_artifact(approval.evidence.model_dump()):
                reasons.append('approval_evidence_unavailable')
        if checks.get('amount_semantics')!='passed':
            reasons.append('amount_semantics_unresolved')
    exploratory=False
    if capability=='reference_context':
        if inputs.reference_status=='unavailable':
            reasons.append('reference_unavailable')
        elif inputs.reference_status=='unknown':
            exploratory=True
    status='blocked' if reasons else ('exploratory' if exploratory else 'available')
    if exploratory:
        reasons.append('unknown_reference_history')
    payload={'contract_version':1,'kind':'capability_result','capability':capability,'status':status,
        'reasons':sorted(set(reasons)),'scope':deepcopy(ledger['scope']),'scope_hash':ledger['scope_hash'],
        'cohort_hash':canonical_id('quality_cohort',{key:value for key,value in ledger['scope'].items() if key!='revision_ids'}),
        'ledger_id':ledger['ledger_id'],'policy_hash':canonical_id('capability_policy',model.model_dump()),
        'policy_basis':model.model_dump(mode='json'),'coverage':{'input_rows':ledger['input_rows'],
        'selected_rows':ledger['selected_rows'],'primary_exclusions':deepcopy(ledger['primary_exclusions']),
        'denominator':'original_source_rows','suppressed_absence':'unknown'}}
    payload['decision_id']=canonical_id('capability_result',payload)
    return payload
