"""Exact reviewed semantic mappings applied to located logical source records."""
from datetime import date, timedelta
import json
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.curation.common import NormalizationPolicy, calendar_date
from fiscal_sentry.curation.normalize import normalize_cell
from fiscal_sentry.quality.contracts import Hash, Text


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)


class StatusMapping(Strict):
    code: Text
    description: Text
    category: Literal['active','inactive']


class InterpretationPolicy(Strict):
    version: Text
    fixture_only: bool
    reviewer: Text|None
    review_evidence: Text|None
    normalization: NormalizationPolicy
    action_normalization: NormalizationPolicy
    enrollment_statuses: list[StatusMapping]
    action_reasons: dict[str,Literal['revocation','context']]
    history_completeness: Literal['unknown','partial','complete']
    max_reference_rows: StrictInt=Field(default=10000,ge=1,le=100000)

    @model_validator(mode='after')
    def distinct(self):
        pairs=[(item.code,item.description) for item in self.enrollment_statuses]
        if len(pairs)!=len(set(pairs)):raise ValueError('Status pairs must have one reviewed meaning')
        if (self.reviewer is None)!=(self.review_evidence is None):raise ValueError('Review identity and evidence must be supplied together')
        if any(not text.strip() or text!=text.strip() for text in self.action_reasons):raise ValueError('Action source strings must be exact')
        return self

    @property
    def reviewed(self):
        return self.reviewer is not None and bool(self.enrollment_statuses or self.action_reasons)


class Locator(Strict):
    source_revision_id: Hash
    row_group: StrictInt=Field(ge=0)
    row_in_group: StrictInt=Field(ge=0)
    physical_ordinal: StrictInt=Field(ge=0)
    source_row_id: Hash

    @model_validator(mode='after')
    def identity(self):
        expected=canonical_id('source_row',{'revision_id':self.source_revision_id,'row_group':self.row_group,'row_in_group':self.row_in_group})
        if self.source_row_id!=expected:raise ValueError('Physical locator identity differs')
        return self


class Reference(Strict):
    contract_version: Literal[1]=1
    kind: Literal['enrollment','action']
    npi: str|None
    npi_status: str
    state: str|None
    semantic_status: Literal['active','inactive','revocation','context','unknown']
    interpretation_status: Literal['interpreted','uninterpretable','blocked']
    interval_status: str
    start: str|None
    end_exclusive: str|None
    scope: dict[str,object]
    locator: Locator
    source_dates: dict[str,str|None]
    history_completeness: Literal['unknown','partial','complete']
    policy_hash: Hash
    original: dict[str,object]
    flags: list[str]
    reference_id: Hash


def resolve_policy(policy):
    model=InterpretationPolicy.model_validate(policy)
    return model,canonical_id('reference_policy',model.model_dump())


def interpret_reference(kind:str,row:dict[str,object],metadata:dict[str,object],policy:dict[str,object])->dict[str,object]:
    model,policy_hash=resolve_policy(policy)
    if kind not in {'enrollment','action'}:raise ValueError('Unknown reference source')
    cohort=metadata.get('cohort')
    if not isinstance(cohort,str) or not cohort.strip():raise ValueError('Reference cohort is required')
    if model.fixture_only and cohort!='fictional':raise ValueError('Synthetic mappings cannot interpret live sources')
    locator=Locator.model_validate({key:row[key] for key in Locator.model_fields if key in row}).model_dump()
    dates={}
    for name in ('observed','release','extract'):
        value,status=calendar_date(metadata.get(name),NormalizationPolicy(version='reference-metadata-v1'))
        if status not in {'valid','missing'} or name=='observed' and status!='valid':raise ValueError('Reference observation dates must be explicit ISO dates')
        dates[name]=value.isoformat() if value else None
    normalization=model.normalization if kind=='enrollment' else model.action_normalization
    normalized=normalize_cell('enrollment' if kind=='enrollment' else 'revoked',row,normalization.model_dump())
    start=normalized.get('start') if kind=='enrollment' else normalized.get('effective_date')
    end=normalized.get('end_exclusive') if kind=='enrollment' else None
    interval=normalized.get('interval_status','unsupported')
    if kind=='enrollment':
        semantic=next((entry.category for entry in model.enrollment_statuses if (entry.code,entry.description)==(row.get('status_code'),row.get('status_description'))),'unknown')
        supported=bool(model.enrollment_statuses)
    else:
        semantic=model.action_reasons.get(row.get('reason'),'unknown');supported=bool(model.action_reasons)
        expiration=normalized['bar_expiration'];interval='unsupported'
        if normalization.end_mode=='inclusive' and start is not None:
            if expiration is None and normalized['bar_expiration_status']=='missing' and normalization.absent_end_open:interval='open_ended'
            elif expiration is not None and expiration<start:interval='reversed'
            elif expiration is not None:
                try:end=expiration+timedelta(days=1);interval='interpreted'
                except OverflowError:interval='overflow'
        if interval not in {'interpreted','open_ended'}:start=end=None
    interpreted=semantic!='unknown' and interval in {'interpreted','open_ended'} and normalized['npi_status']=='structurally_valid'
    state=normalized.get('state',row.get('state'))
    if state is not None and (not isinstance(state,str) or not state.strip()):state=None
    payload={'contract_version':1,'kind':kind,'npi':normalized['npi'],'npi_status':normalized['npi_status'],
             'state':state,'semantic_status':semantic,'interpretation_status':'blocked' if not model.reviewed or not supported else 'interpreted' if interpreted else 'uninterpretable',
             'interval_status':interval,'start':start.isoformat() if start else None,'end_exclusive':end.isoformat() if end else None,
             'scope':{'dataset':'enrollment' if kind=='enrollment' else 'revoked','program':'Medicaid' if kind=='enrollment' else 'Medicare','provider_role':'provider','cohort':cohort,'revision_ids':[locator['source_revision_id']]},
             'locator':locator,'source_dates':dates,'history_completeness':model.history_completeness,
             'policy_hash':policy_hash,'original':json.loads(canonical_json(row)),'flags':normalized['flags']}
    return Reference.model_validate(payload|{'reference_id':canonical_id('interpreted_reference',payload)}).model_dump()


def validate_reference(value,policy_hash):
    model=Reference.model_validate(value);data=model.model_dump()
    if data['policy_hash']!=policy_hash or data['reference_id']!=canonical_id('interpreted_reference',model.model_dump(exclude={'reference_id'})):
        raise ValueError('Reference differs from its pinned interpretation')
    return data
