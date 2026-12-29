"""Analyst reasoning over immutable national cells and provisional context.

The native R001 dossier supplies released lines, never payer state, adjudication,
patients or service units. Uploaded context cannot qualify a reference policy.
"""
from copy import deepcopy
from datetime import date, timedelta
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator
from fraud_buster.references.temporal import month_interval

Hash = Annotated[str, StringConstraints(pattern=r'^[0-9a-f]{64}$')]
Text = Annotated[str, StringConstraints(min_length=1, max_length=4000, pattern=r'\S')]
Outcome = Literal['explained','data_defect','unresolved','supported_concern']
DISPOSITIONS = dict(explained='no_issue',data_defect='data_defect',unresolved='insufficient_evidence',supported_concern='further_review')


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)


class Citation(Strict):
    evidence_ids: list[Hash] = Field(max_length=100)

    @field_validator('evidence_ids')
    @classmethod
    def distinct(cls, value):
        if len(value)!=len(set(value)):raise ValueError('Duplicate evidence ID')
        return value


class Observation(Citation):
    text: Text
    kind: Literal['source_observation','analyst_assertion','supplement_context']
    evidence_ids: list[Hash] = Field(min_length=1,max_length=100)


class ExplanationCheck(Citation):
    explanation: Text
    result: Literal['supports','does_not_explain','unknown']
    rationale: Text

    @model_validator(mode='after')
    def cited(self):
        if self.result!='unknown' and not self.evidence_ids:raise ValueError('An explanation result requires cited evidence')
        return self


class SupplementMetric(Strict):
    label: Text
    value: str = Field(pattern=r'^(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,12})?$')
    unit: Literal['released_lines_per_beneficiary_source_cell','dimensionless_ratio','released_lines','reported_service_units']
    supplement_id: Hash


class ProviderAssessment(Strict):
    dossier_id: Hash
    mechanism: Text
    mechanism_type: Literal['reporting_pattern','action_applicability','improper_payment','other']
    observed_facts: list[Observation] = Field(min_length=1,max_length=50)
    interpretation: Text
    explanation_checks: list[ExplanationCheck] = Field(min_length=1,max_length=20)
    context_evidence_ids: list[Hash] = Field(max_length=20)
    reconciliation_rationale: Text
    outcome: Outcome
    unresolved_questions: list[Text] = Field(max_length=50)
    requested_records: list[Text] = Field(max_length=50)
    supplemental_metrics: list[SupplementMetric] = Field(default_factory=list,max_length=20)

    @model_validator(mode='after')
    def valid(self):
        if len(set(self.context_evidence_ids))!=len(self.context_evidence_ids):raise ValueError('Duplicate context evidence')
        if self.outcome=='explained' and not any(c.result=='supports' for c in self.explanation_checks):raise ValueError('Explained requires a cited supporting explanation')
        return self


def material_assessments(case):
    """Omit the unused feature so existing readiness digests remain identical."""
    return {'provider_assessments':case['provider_assessments']} if case.get('provider_assessments') else {}


def _date(value):
    if value is None:return None
    parsed=date.fromisoformat(value)
    if parsed.isoformat()!=value:raise ValueError('Context dates must be ISO dates')
    return parsed


def _context(item, ref):
    lower=_date(item['effective_start']);last=_date(item['effective_end'])
    if last and (not lower or last<lower):raise ValueError('Invalid effective interval')
    upper=last+timedelta(days=1) if last and last<date.max else date.max
    for key in ('observed_at','known_at','retrieved_at'):_date(item[key])
    known=_date(item['known_at'])
    scope=item['applicability_scope'];first=_date(scope['observation_start']);end=_date(scope['observation_end'])
    if end and (not first or end<first):raise ValueError('Invalid observation interval')
    start=month_interval(ref['window']['start_month'])[0]
    stop=month_interval(ref['window']['end_month'])[1]
    observation='unknown' if first is None or end is None else 'outside_primary_window' if end<start or first>=stop else 'overlaps_primary_window'
    months=[]
    for month in ref['bundle']['calculation']['scoring_months']:
        a,b=month_interval(month)
        relation='unknown' if lower is None else 'before_action' if lower>=b else 'after_effective_end' if upper<=a else 'boundary_ambiguity' if a<lower<b or a<upper<b else 'effective_overlap'
        months.append(dict(month=month,relation=relation,knowledge_status='unknown' if known is None else 'later_known_context' if known>=b else 'known_by_month_end'))
    subject=ref['subject'];expected=dict(npi=subject['npi'],provider_role=subject['role'],program=subject['program'],state=None,service=subject['code'])
    checks={key:'unknown' if value is None or scope[key] is None else 'matched' if value==scope[key] else 'mismatch' for key,value in expected.items()}
    return {k:deepcopy(item[k]) for k in ('supplement_id','title','qualification','effective_start','effective_end','observed_at','known_at','retrieved_at','applicability_scope','conflicts')}|dict(scope_checks=checks,dossier_window=deepcopy(ref['window']),scoring_month_action_comparisons=months,observation_relation=observation)


def record_provider_assessment(case, person, parameters):
    data=ProviderAssessment.model_validate(parameters).model_dump()
    ref=next((r for r in case.get('provider_refs',[]) if r['dossier_id']==data['dossier_id']),None)
    if ref is None:raise ValueError('Dossier is not attached to this case')
    supplements={s['supplement_id']:s for s in case.get('supplements',[])}
    allowed={ref['bundle_id']}|set(supplements)
    for fact in data['observed_facts']:
        if not set(fact['evidence_ids'])<=allowed:raise ValueError('Fact evidence is not attached to this dossier case')
        if fact['kind']=='source_observation' and set(fact['evidence_ids'])!={ref['bundle_id']}:raise ValueError('Source observations must cite the immutable dossier')
        if fact['kind']=='supplement_context' and not set(fact['evidence_ids'])<=set(supplements):raise ValueError('Supplement context must cite provisional supplements')
    for check in data['explanation_checks']:
        if not set(check['evidence_ids'])<=allowed:raise ValueError('Explanation evidence is not attached to this case')
    if not set(data['context_evidence_ids'])<=set(supplements):raise ValueError('Applicability context must be attached supplemental evidence')
    for metric in data['supplemental_metrics']:
        if metric['supplement_id'] not in supplements:raise ValueError('Metric requires provisional supplement context')
        metric.update(qualification='provisional',assertion_status='analyst_transcribed')
    contexts=[_context(supplements[i],ref) for i in data['context_evidence_ids']]
    gaps=['source_payer_state_unknown','source_adjudication_unknown','qualified_reference_unavailable']
    if any(c['result']=='unknown' for c in data['explanation_checks']):gaps.append('explanations_unresolved')
    if data['unresolved_questions']:gaps.append('unresolved_questions')
    outcome=data['outcome']
    if outcome=='supported_concern' and (data['mechanism_type'] in {'action_applicability','improper_payment'} or len(gaps)>3):outcome='unresolved'
    calculation=ref['bundle']['calculation']
    monthly=[dict(month=m,released_lines=n) for m,n in zip(calculation['baseline_months']+calculation['scoring_months'],calculation['baseline_counts']+calculation['scoring_counts'],strict=True)]
    result=data|dict(requested_outcome=data['outcome'],outcome=outcome,suggested_disposition=DISPOSITIONS[outcome],gap_reasons=gaps,actor=person.sub,sequence=case['version']+1,
        source_measurement=dict(unit='released_lines',monthly_counts=monthly,service_units='unknown',beneficiary_ratio_status='unavailable',beneficiary_ratio_reason='Native row map does not retain patients; no denominator can be inferred'),
        reconciliation=dict(status='provisional' if contexts else 'unknown',source_payer_state=None,source_adjudication='unknown',qualified_reference_status='unavailable',contexts=contexts),
        fraud_conclusion='not_established',monetary_conclusion='unqualified')
    case.setdefault('provider_assessments',[]).append(result)
