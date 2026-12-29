"""Ordered evidence changes, selective invalidation and explicit human resolution."""
from datetime import datetime, UTC
from typing import Annotated, Literal
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.auth import principal
from fraud_buster.automation.routing import (
    check_access, eligible, ensure_task, fingerprint, policy, protected_state, transition,
)
from fraud_buster.cases.independent import invalidate_round, resolve_person
from fraud_buster.cases.service import event, get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import registry, reviews
from fraud_buster.pipelines.invalidation import plan_link_invalidation


Handle = Annotated[str,Field(pattern=r'^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,127}$')]


class Edition(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    source: Handle
    digest: registry.Digest
    sequence: int = Field(gt=0,le=2**63-1)
    status: Literal['current','withdrawn'] = 'current'
    findings: list[Handle] = Field(default_factory=list,max_length=128)
    claim_roots: list[Handle] = Field(default_factory=list,max_length=128)
    review_rounds: list[Handle] = Field(default_factory=list,max_length=128)
    source_version: Handle | None = None
    rule_version: Handle | None = None


def _impact(before,after):
    names=set(after['findings']) | set((before or {}).get('findings',[]))
    legacy=not after['findings'] or (before is not None and not before['findings'])
    if legacy:
        names.add('legacy')
    nodes=names | {'identifiers','volume'}
    assets=[dict(asset_id=k,kind='evidence',months=[],uses_references=legacy or k in names,depends_on=[])
            for k in sorted(nodes)]
    def digest(entry):
        return canonical_id('finding_inputs',{k:v for k,v in (entry or {}).items() if k!='sequence'})
    plan=plan_link_invalidation(digest(before),digest(after),dict(contract_version=1,assets=assets,
       cached_outputs={},base_fingerprints={name:digest(before) for name in nodes}))
    return sorted(names), plan


def _note(cur,case,state,actor,entry,settings,now,*,new_material=False):
    source=entry['source']
    cur.execute('''SELECT dependency FROM review_edition WHERE case_id=%s AND source=%s
                   ORDER BY sequence DESC LIMIT 1''',(case['case_id'],source))
    row=cur.fetchone()
    before=row and row['dependency']
    if before and entry['sequence']<=before['sequence']:
        if entry['sequence']==before['sequence'] and entry!=before:
            raise IdempotencyConflict('Conflicting evidence under the same sequence')
        return None
    affected,plan=_impact(before,entry)
    task=None
    if (before or new_material or entry['status']=='withdrawn') and plan['invalidated_assets']:
        owner=case['assignee']
        if policy(settings):
            try:
                eligible(settings,case,state,owner)
            except Forbidden:
                owner=policy(settings)['supervisor']
                eligible(settings,case,state,owner)
        closed=case['state']=='closed'
        def label(item):
            if not item:
                return 'unrecorded'
            version=item['source_version'] or str(item['sequence'])
            return f"{version} ({item['status']}, {item['digest'][:12]})"
        chain=[source,*entry['claim_roots'],*entry['review_rounds'],*affected]
        detail=dict(reason='Changed evidence needs independent verification',
                    change=label(before)+' → '+label(entry),dependency=' → '.join(chain),
                    next_step='Consider reopening' if closed else 'Recheck the affected evidence and record the result')
        task,_=ensure_task(cur,case,'proposed_reopening' if closed else 'reassessment',owner,
                           [source,entry['sequence']],detail,actor,settings,now)
    cur.execute('''INSERT INTO review_edition(case_id,source,sequence,observed_at,actor,digest,dependency,plan,task_id)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
                (case['case_id'],source,entry['sequence'],now,actor,entry['digest'],
                 Jsonb(entry),Jsonb(plan),task))
    return dict(affected=affected if task else [],task=task)


def receipt(cur,case,state,ref,actor,settings,now):
    """Called inside the native receipt transaction, before any new export can freeze."""
    history=[e for r in state['requests'] for e in r['history'] if e['finding_id']==ref.finding_id]
    rounds=[r for r in state.get('reviews',[]) if r['retired_at']==now.isoformat()]
    entry=Edition(source=ref.finding_id,sequence=len(history),digest=ref.edition().payload_hash,
                  findings=[ref.question_id],source_version=ref.version,
                  review_rounds=[r['round_id'] for r in rounds],claim_roots=[r['line_id'] for r in rounds])
    return _note(cur,case,state,actor,entry.model_dump(),settings,now,new_material=bool(ref.supersedes))


def _revocations(cur,case,state,settings):
    if not settings.get('person_authority'):
        return
    cur.execute('''SELECT round_id,participants FROM independent_round
                   WHERE case_id=%s AND retired_at IS NULL''',(case['case_id'],))
    for row in [*cur.fetchall(),*state.get('reviews',[])]:
        if row.get('retired_at'):
            continue
        for binding in [*row['participants'],*([row['adjudicator']] if 'adjudicator' in row else [])]:
            try:
                current=resolve_person(settings,binding['sub'])
                if policy(settings):
                    eligible(settings,case,state,binding['sub'],reviewer=True)
                if binding==current or binding==reviews._binding(current):
                    continue
            except Forbidden:
                pass
            rid=str(row['round_id'])
            yield Edition(source='authority.'+rid,sequence=1,digest=canonical_id('stale_binding',dict(round=rid)),
                 status='withdrawn',findings=['volume'] if 'line_id' in row else ['review'],
                 review_rounds=[rid],claim_roots=[row['line_id']] if 'line_id' in row else []).model_dump()
            break


def observe(connection,case_id,actor,editions,*,settings,now=None):
    """Trusted processing only. Never accept client-supplied editions as receipts."""
    now=now or datetime.now(UTC)
    person=principal(actor)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        case=get_case(connection,case_id,actor,lock=True)
        if 'administrator' not in person.roles and person.sub!=case['assignee']:
            raise Forbidden('Only a scoped operator or the current owner may inspect changes')
        state=protected_state(cur,case)
        registry.require_scopes(person,state.get('requests',[]))
        result=dict(status='unchanged',version=case['version'],affected=[],tasks=[])
        accepted=[Edition.model_validate(item).model_dump() for item in editions]
        for entry in [*accepted,*_revocations(cur,case,state,settings)]:
            outcome=_note(cur,case,state,person.sub,entry,settings,now)
            if outcome:
                result['status']='updated'
                if outcome['task']:
                    result['tasks'].append(outcome['task'])
                    result['affected'].extend(outcome['affected'])
        if not result['tasks']:
            return result
        result.update(status='reassess',affected=sorted(set(result['affected'])))
        if case['state']!='closed':
            cur.execute('UPDATE review_approval SET valid=false WHERE case_id=%s AND valid',(case_id,))
            if case.get('independent_review'):
                invalidate_round(cur,case)
            if case['state']=='ready_for_external_review':
                case['state']='in_review'
            case.update(version=case['version']+1,readiness=None,approval_basis_hash=None)
            if state:
                case['deep_verified']=False
            event(cur,case,person.sub,dict(command_id=str(uuid4()),type='evidence_change',
                  reason='Recheck affected findings before approval',evidence_refs=[],parameters={}),result['version'])
            result['version']=case['version']
        return result


def require_current(cur,case):
    cur.execute("""SELECT 1 FROM review_task WHERE case_id=%s AND kind IN ('reassessment','proposed_reopening')
                   AND status IN ('pending','paused','acknowledged') LIMIT 1""",(case['case_id'],))
    if cur.fetchone():
        raise IdempotencyConflict('Current evidence requires human reassessment before approval')


class Resolution(BaseModel):
    model_config=ConfigDict(strict=True,extra='forbid',str_strip_whitespace=True)
    version: int=Field(ge=1)
    reason: str=Field(min_length=1,max_length=1000)


def resolve(connection,task_id,actor,body,*,settings):
    person=principal(actor)
    review_role(person)
    answer=Resolution.model_validate(body)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT case_id FROM review_task WHERE task_id=%s AND
                       kind IN ('reassessment','proposed_reopening')""",(task_id,))
        item=cur.fetchone()
        if not item:
            raise Forbidden('Unavailable reassessment')
        case=get_case(connection,str(item['case_id']),actor,lock=True)
        if case['assignee']!=person.sub:
            raise Forbidden('Only the current assignee may record the verification')
        if case['state']=='closed':
            raise IdempotencyConflict('An authorized reopening is required first')
        check_access(cur,settings,case,person)
        fingerprint(settings,person.sub)
        if case.get('oig_receipt'):
            from fraud_buster.oig import adjudication
            adjudication.require_current(cur,case,person,settings)
        if case['version']!=answer.version:
            raise StaleVersion('Review the current evidence first')
        cur.execute('SELECT dependency FROM review_edition WHERE task_id=%s',(task_id,))
        entry=cur.fetchone()['dependency']
        state=protected_state(cur,case)
        if state:
            from fraud_buster.deep_dive.workspace import operate
            view=operate(connection,case['case_id'],person,settings)
            current=view['reviews']['decisions']
            for key in entry['findings']:
                if key in ('volume','identifiers') and (key not in current or
                        current[key]['outcome']=='missing_evidence' or
                        set(current[key].get('review_round_ids',[])) & set(entry['review_rounds'])):
                    raise IdempotencyConflict('A current independent finding is required')
        transition(cur,task_id,'completed',person.sub,answer.reason,datetime.now(UTC))
        return dict(status='completed')
