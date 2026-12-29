"""Trusted exclusion intake. No identifier lookup or client-provided evidence endpoint."""
from datetime import date
from typing import Annotated, Literal
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from fraud_buster.api.auth import DataScope, principal
from fraud_buster.automation.routing import route
from fraud_buster.cases.service import authorize, event, review_role
from fraud_buster.contracts.identity import canonical_id

Digest = Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]
Month = Annotated[str, Field(pattern=r'^[0-9]{4}-(0[1-9]|1[0-2])$')]
Code = Annotated[str, Field(pattern=r'^[A-Z0-9]{5}$')]


class Episode(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    subject_key: Digest
    tag: str = Field(pattern=r'^O[0-9]{2,5}$')
    start: str
    end: str | None = None
    roles: list[Literal['billing','servicing']] = Field(min_length=1)
    months: list[Month] = Field(min_length=1)
    codes: list[Code] = Field(min_length=1)
    evidence_refs: list[Digest] = Field(min_length=1)
    unknown_servicer: bool = False
    ambiguous: bool = False

    @model_validator(mode='after')
    def normalize(self):
        start = date.fromisoformat(self.start)
        end = date.fromisoformat(self.end) if self.end else None
        if self.start != start.isoformat() or (self.end is not None and
                (not end or self.end != end.isoformat() or end < start)):
            raise ValueError('Invalid episode boundary')
        for key in ('roles', 'months', 'codes', 'evidence_refs'):
            setattr(self, key, sorted(set(getattr(self, key))))
        return self


class Batch(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    scopes: list[DataScope] = Field(min_length=1)
    classification: Literal['historical','synthetic']
    release_family: str = Field(pattern=r'^[a-zA-Z0-9_.:-]{1,100}$')
    run_id: Digest


def _accept(cur, person, scope_key, episode, pin):
    # A release family is small. Serializing alias assignment within this scope
    # also covers the first insert, where no existing case can be locked.
    cur.execute('SELECT pg_advisory_xact_lock(%s)', (int(scope_key[:15],16),))

    def hold(reason):
        key = canonical_id('oig_exception', dict(episode=episode.model_dump(),
                          scope=scope_key, pin=pin['bundle_id'], reason=reason))
        cur.execute("""INSERT INTO oig_exception(event_key,run_id,reason,scope_key,episode,actor)
                      VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (key, pin['run_id'], reason, scope_key, Jsonb(pin), person.sub))
        return dict(action='exception', reason=reason, case_id=None, pin=None)

    subject = episode.subject_key
    cur.execute("""SELECT subject_key, tag FROM oig_alias
                   WHERE scope_key=%s AND (subject_key=%s OR tag=%s)""",
                (scope_key, subject, episode.tag))
    aliases = cur.fetchall()
    if episode.ambiguous or any(a['subject_key']!=subject or a['tag']!=episode.tag for a in aliases):
        return hold('ambiguous_identity')
    if not aliases:
        cur.execute('INSERT INTO oig_alias(scope_key,subject_key,tag) VALUES (%s,%s,%s)',
                    (scope_key,subject,episode.tag))
    # Match every retained interval, including extensions pinned after creation.
    cur.execute("""SELECT c.payload FROM oig_episode e JOIN review_case c USING(case_id)
                   WHERE e.scope_key=%s AND e.subject_key=%s AND EXISTS (
                      SELECT 1 FROM oig_pin p WHERE p.case_id=e.case_id
                      AND daterange((pin->>'start')::date,(pin->>'end')::date,'[]')
                          && daterange(%s::date,%s::date,'[]'))
                   ORDER BY c.case_id FOR UPDATE OF c""",
                (scope_key,subject,episode.start,episode.end))
    matches = [r['payload'] for r in cur.fetchall()]
    for case in matches:
        authorize(person,case)
    if len(matches)>1:
        return hold('multiple_episodes')
    digest = pin['bundle_id']
    if matches:
        case = matches[0]
        if any(p['bundle_id']==digest for p in case['oig_refs']):
            return dict(action='reused', reason='same_evidence', case_id=case['case_id'], pin=digest)
        if (case['state']!='open' or case['assignee'] or case.get('readiness')
                or case.get('independent_review') or case.get('supplements') or case['notes']):
            return hold('protected_review')
        case['oig_refs'].append(pin)
        case['version'] += 1
        action, kind, reason = 'appended', 'attach_oig', 'Overlapping exclusion evidence'
    else:
        case = dict(contract_version=1, case_id=str(uuid4()), version=1, state='open',
                    disposition=None, assignee='', title='OIG review '+episode.tag, signals=[],
                    oig_refs_version=1, oig_refs=[pin], notes=[], readiness=None,
                    approval_basis_hash=None, last_event_sequence=1)
        # Use an independent internal creation token. The episode lock and
        # immutable pins, rather than a caller-supplied key, govern replay.
        cur.execute("""INSERT INTO review_case(case_id,principal_id,idempotency_key,body_hash,
                       original_response,state,assignee,version,payload)
                       VALUES(%s,%s,%s,%s,%s,'open','',1,%s)""",
                    (case['case_id'], person.sub, 'oig-'+case['case_id'],digest,Jsonb(case),Jsonb(case)))
        cur.execute("""INSERT INTO oig_episode(case_id,scope_key,subject_key,start_date,end_date)
                       VALUES(%s,%s,%s,%s,%s)""",
                    (case['case_id'],scope_key,subject,episode.start,episode.end))
        action, kind, reason = 'created', 'create', 'Exclusion episode for review'
    result = event(cur, case, person.sub, dict(command_id='oig-'+digest,type=kind,reason=reason,
                   evidence_refs=[digest],parameters=dict(run_id=pin['run_id'])),case['version']-1)
    if not matches:
        cur.execute('UPDATE review_case SET original_response=%s WHERE case_id=%s',
                    (Jsonb(result),case['case_id']))
    cur.execute("""INSERT INTO oig_pin(case_id,bundle_id,version,pin) VALUES(%s,%s,%s,%s)""",
                (case['case_id'],digest,case['version'],Jsonb(pin)))
    return dict(action=action, reason=reason, case_id=case['case_id'], pin=digest)


def intake(connection, actor, *, scopes, release_family, run_id, classification, episode):
    """Accept a detected, pseudonymous episode from a scoped worker only."""
    person = principal(actor)
    person.require_action('analysis')
    review_role(person)
    batch = Batch(scopes=scopes, release_family=release_family, run_id=run_id,
                  classification=classification)
    item = Episode.model_validate(episode)
    grants = sorted([s.model_dump() for s in batch.scopes], key=lambda s: tuple(s.values()))
    if (len({s['program'] for s in grants}) != 1 or
            not set(item.roles) <= {s['provider_role'] for s in grants if s['dataset']=='hcpcs'}):
        raise ValueError('Every matched role needs an explicit procedure grant in the same program')
    for grant in grants:
        person.require_scope(grant)
    namespace = dict(release_family=release_family,classification=classification,
                     required_scopes=grants)
    scope_key = canonical_id('oig_scope',namespace)
    primary = next(s for s in grants if s['dataset']=='hcpcs' and s['provider_role']==item.roles[0])
    pin = namespace | dict(contract_version=1,run_id=run_id,scope=primary) | item.model_dump(
        exclude={'subject_key','ambiguous'})
    pin['bundle_id'] = canonical_id('oig_pin',pin)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        return _accept(cur,person,scope_key,item,pin)


def dispatch(connection, actor, *, episodes, settings=None, **batch):
    """Worker boundary for exclusion intake. Do not run the growth detector."""
    outcomes = []
    for episode in episodes:
        with connection.transaction():
            result = intake(connection,actor,episode=episode,**batch)
            if result['case_id'] and settings:
                result['routing'] = route(connection,result['case_id'],actor,settings=settings)
            outcomes.append(result)
    return outcomes
