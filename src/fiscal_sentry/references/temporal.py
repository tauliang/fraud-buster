"""One role-aware result per activity month, preserving each physical reference."""
from collections import defaultdict
from datetime import date
from typing import Literal
from pydantic import Field
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.curation.common import npi
from fiscal_sentry.quality.contracts import Scope, Hash
from fiscal_sentry.references.adapters import Strict, resolve_policy, validate_reference


class Subject(Strict):
    npi: str
    role: Literal['billing','provider']
    program: Literal['Medicaid','Medicare']
    dataset: Literal['hcpcs','ndc','enrollment','revoked']
    cohort: str
    revision_ids: list[Hash]=Field(min_length=1)
    state: str|None=None


class Match(Strict):
    contract_version: Literal[1]=1
    match_id: Hash
    subject: Subject
    scope: Scope
    month: str
    month_interval: dict[str,str]
    source_cell_multiplier: Literal[1]=1
    temporal_status: Literal['known_overlap','no_public_match','conflicting_status','boundary_ambiguity','unusable_identity','insufficient_history']
    program_scope_status: Literal['cross_program_context','activity_state_unknown','state_specific_context','unknown']
    history_completeness: Literal['unknown','partial','complete']
    knowledge_status: Literal['later_observed_reference','contemporaneously_observed','no_public_reference']
    capability: dict[str,object]
    categories: list[str]
    policy_hash: Hash
    reference_input_ids: list[Hash]
    reference_scopes: list[Scope]
    matching_locators: list[dict[str,object]]
    later_context: list[dict[str,object]]
    exhibits: list[dict[str,object]]
    coverage: dict[str,int]
    limitations: list[str]


def month_interval(month):
    if not isinstance(month,str) or len(month)!=7:raise ValueError('Month must use YYYY-MM')
    start=date.fromisoformat(month+'-01')
    if start.isoformat()[:7]!=month:raise ValueError('Invalid month')
    end=date(start.year+(start.month==12),start.month%12+1,1)
    return start,end


def match_month(subject:dict[str,object],month:str,references:list[dict[str,object]],policy:dict[str,object])->dict[str,object]:
    person=Subject.model_validate(subject);scope=Scope.model_validate({k:v for k,v in person.model_dump().items() if k not in {'npi','state','role'}}|{'provider_role':person.role}).model_dump()
    start,end=month_interval(month);model,policy_hash=resolve_policy(policy)
    if not isinstance(references,list) or len(references)>model.max_reference_rows:raise ValueError('Reference population exceeds the complete pilot budget')
    if model.fixture_only and person.cohort!='fictional':raise ValueError('Synthetic policy cannot match a live cohort')
    refs=[validate_reference(value,policy_hash) for value in references]
    if any(item['scope']['cohort']!=person.cohort for item in refs):raise ValueError('Reference and activity cohorts must agree')
    locators=[item['locator']['source_row_id'] for item in refs]
    if len(locators)!=len(set(locators)):raise ValueError('Reference physical locators must be distinct')
    refs.sort(key=lambda item:item['reference_id'])
    relevant=[item for item in refs if item['npi']==person.npi]
    matches=[];later=[];unknown=[];exhibits=[];boundary=False
    groups=defaultdict(list)
    for item in relevant:
        lower=date.fromisoformat(item['start']) if item['start'] else None
        upper=date.fromisoformat(item['end_exclusive']) if item['end_exclusive'] else date.max
        state_match=item['kind']=='action' or person.state is None or item['state'] is None or person.state==item['state']
        if item['interpretation_status']!='interpreted':relation='uninterpretable';unknown.append(item)
        elif not state_match:relation='state_mismatch'
        elif lower>=end:relation='later_context';later.append(item)
        elif lower<end and upper>start:
            relation='overlap';matches.append(item)
            boundary=boundary or start<lower<end or start<upper<end
            if item['kind']=='enrollment' and item['state'] is not None:groups[(item['scope']['program'],item['state'])].append((item,lower,upper))
        else:relation='outside_month'
        exhibits.append(item|{'temporal_relation':relation})
    conflict=False
    for entries in groups.values():
        for index,(left,a,b) in enumerate(entries):
            for right,c,d in entries[index+1:]:
                if left['semantic_status']!=right['semantic_status'] and max(start,a,c)<min(end,b,d):conflict=True
    blocked=not model.reviewed or any(item['interpretation_status']=='blocked' for item in relevant)
    usable=npi(person.npi)[1]=='structurally_valid' and npi(person.npi)[0]==person.npi
    status='unusable_identity' if not usable else 'insufficient_history' if blocked else 'conflicting_status' if conflict else 'boundary_ambiguity' if boundary else 'known_overlap' if matches else 'insufficient_history' if unknown else 'no_public_match'
    categories=[]
    if not blocked and usable:
        if conflict:categories.append('conflicting_status')
        if boundary:categories.append('boundary_ambiguity')
        if any(item['kind']=='action' and item['semantic_status']=='revocation' for item in matches):categories.append('contemporaneous_action')
    programs={item['scope']['program'] for item in matches}
    scope_status='cross_program_context' if any(program!=person.program for program in programs) else 'activity_state_unknown' if matches and (person.state is None or any(item['state'] is None for item in matches)) else 'state_specific_context' if matches else 'unknown'
    reference_scopes={canonical_id('reference_scope',item['scope']):Scope.model_validate(item['scope']).model_dump() for item in refs}
    history={item['history_completeness'] for item in relevant}
    completeness='unknown' if not history or 'unknown' in history else 'partial' if 'partial' in history else 'complete'
    data={'contract_version':1,'subject':person.model_dump(),'scope':scope,'month':month,'month_interval':{'start':start.isoformat(),'end_exclusive':end.isoformat()},
        'source_cell_multiplier':1,'temporal_status':status,'program_scope_status':scope_status,'history_completeness':completeness,
        'knowledge_status':'later_observed_reference' if any(date.fromisoformat(item['source_dates']['observed'])>=end for item in relevant) else 'contemporaneously_observed' if relevant else 'no_public_reference',
        'capability':{'status':'blocked' if blocked else 'available','reasons':['reviewed_mapping_unavailable'] if blocked else [],'policy_version':model.version},
        'categories':categories,'policy_hash':policy_hash,'reference_input_ids':sorted(item['reference_id'] for item in refs),'reference_scopes':[reference_scopes[key] for key in sorted(reference_scopes)],
        'matching_locators':[item['locator'] for item in matches],'later_context':later,'exhibits':exhibits,
        'coverage':{'input_reference_rows':len(refs),'subject_reference_rows':len(relevant),'overlapping_reference_rows':len(matches),'uninterpretable_reference_rows':len(unknown)},
        'limitations':['Reference overlap is contextual, not payable status.','No public match in a partial reference is unknown.','Monthly lines cannot be allocated before or after a midmonth action.','Medicare actions do not establish Medicaid improper payment.','Reference observation dates do not establish historical knowledge.']}
    return Match.model_validate(data|{'match_id':canonical_id('temporal_match',data)}).model_dump()


def validate_match(value):
    model=Match.model_validate(value)
    if model.match_id!=canonical_id('temporal_match',model.model_dump(exclude={'match_id'})):raise ValueError('Temporal match identity differs from its inputs')
    return model.model_dump()
