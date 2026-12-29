"""Scope-checked receipt by opaque reference. Original records stay in the private registry."""
from collections import Counter, defaultdict
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Literal
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.auth import DataScope, principal
from fraud_buster.automation import reassessment, routing
from fraud_buster.cases.independent import invalidate_round, resolve_person
from fraud_buster.cases.service import event, get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import payments
from fraud_buster.oig.origin import Code, Digest, Month

QUESTIONS = {'payment':'remittance', 'delivery':'service_records', 'eligibility':'account'}
EMPTY = dict(payment=dict(status='missing_ledger',net_cents=None),
             eligibility=dict(status='unverified'),delivery=dict(status='unverified'))


class Contract(BaseModel):
    model_config = ConfigDict(strict=True,extra='forbid',hide_input_in_errors=True)


class Submission(Contract):
    expected_version: int = Field(ge=1)
    slot: Digest
    reference: Digest


class Line(payments.Line):
    code: Code
    site: payments.Token
    service_documented: bool = False


class Ledger(Contract):
    complete: bool
    policy_version: payments.Token | None
    lines: list[Line] = Field(max_length=10000)


class Waiver(Contract):
    role: Literal['billing','servicing']
    payee: payments.Token
    start: payments.Day
    end: payments.Day


class Eligibility(Contract):
    role: Literal['billing','servicing']
    payee: payments.Token
    service_date: payments.Day
    account_valid: bool | None
    corrected_account: payments.Token | None
    waiver: Waiver | None
    final_release: Literal['removed','retained'] | None
    documented_service: bool | None


class Receipt(Contract):
    contract_version: Literal[1]
    case_id: str
    case_version: int = Field(ge=1)
    pin: Digest
    classification: Literal['synthetic','historical']
    slot: Digest
    sequence: int = Field(ge=1)
    supersedes: Digest | None
    scope: DataScope
    period: list[Month] = Field(min_length=2,max_length=2)
    payer: payments.Token
    account: payments.Token
    custodian: payments.Token
    authority: payments.Token
    available_at: str
    expires_at: str
    ledger: Ledger | None
    eligibility: Eligibility | None


def _validate_lines(record,pin,cutoff):
    for line in record.ledger.lines:
        listed = line.biller_key if record.scope.provider_role=='billing' else line.clinician_key
        if (line.program!=record.scope.program or line.payer!=record.payer or listed!=record.account or
                line.code not in pin['codes'] or
                line.service_date[:7] not in pin['months'] or len(line.modifiers)!=len(set(line.modifiers))):
            raise ValueError('Unaligned service')
        previous,seen,last = None,set(),line.service_date
        for index,item in enumerate(line.events,1):
            if (item.sequence!=index or item.previous!=previous or item.event_id in seen
                    or not last<=item.decided_on<=cutoff):
                raise ValueError('Invalid transaction order')
            previous,last = item.event_id,item.decided_on
            seen.add(previous)


def _payment(ledger):
    """Net one payer-local version chain per root before comparing distinct settled roots."""
    if not ledger or not ledger.lines:
        return EMPTY['payment']
    roots,ids,conflicts = {},{},set()
    copies = 0
    for line in ledger.lines:
        key = line.local_key
        if ids.setdefault(line.line_id,key)!=key or line.cross_payer_match:
            conflicts.add(key)
        if key in roots:
            if roots[key]!=line:
                conflicts.add(key)
            else:
                copies += 1
        roots[key] = line
    decisions = [payments._decide(line,ledger,'conflict' if key in conflicts else None)
                 for key,line in roots.items()]
    counts = Counter(d.status for d in decisions)
    stages = Counter(e.kind for line in roots.values() for e in line.events)
    details = dict(roots=len(roots), statuses=dict(counts), repeated_rows=copies, stages=dict(stages))
    if any(d.net is None for d in decisions):
        return details | dict(status='conflicting_ledger' if ledger.complete and ledger.policy_version
                              else 'missing_ledger',net_cents=None)
    paid = [d.line for d in decisions if d.status=='paid' and d.net>0]
    matched = defaultdict(set)
    for line in paid:
        if line.encounter_key and line.clinician_key:
            identity = (line.patient_key,line.service_date,line.code,line.site,line.units,
                        tuple(sorted(line.modifiers)),line.clinician_key,line.encounter_key)
            matched[identity].add(line.local_key)
    if any(len(group)>1 for group in matched.values()):
        status = 'independent_roots_for_review'
    elif len(paid)>1 and all(l.service_documented and l.encounter_key and l.clinician_key for l in paid
                             ) and len({l.encounter_key for l in paid})==len(paid):
        status = 'documented_services'
    elif len(roots)>1:
        status = 'unresolved'
    elif copies:
        status = 'export_multiplication'
    elif not paid:
        status = decisions[0].status
    elif any(e.kind in ('corrected','replaced') for e in paid[0].events):
        status = 'corrected'
    else:
        status = 'single_root'
    return details | dict(status=status,net_cents=sum(d.net for d in decisions),
                          adjusted_cents=sum(d.reversed_cents for d in decisions),
                          recovered_cents=sum(e.amount_cents for l in roots.values()
                                              for e in l.events if e.kind=='reversed'))


def _eligibility(item):
    if not item:
        return EMPTY['eligibility']
    waiver = item.waiver
    if item.final_release=='removed':
        status = 'removed_from_final'
    elif item.corrected_account and item.corrected_account!=item.payee:
        status = 'corrected_account'
    elif (waiver and waiver.role==item.role and waiver.payee==item.payee
          and waiver.start<=item.service_date<=waiver.end):
        status = 'waiver_applies'
    else:
        status = {True:'account_verified',False:'status_conflict',None:'unverified'}[item.account_valid]
    return dict(status=status,final_release=item.final_release)


def _changes(record,before):
    # A correction is a full edition. Removing a section reopens that question.
    raw = record.model_dump()
    delivery = record.eligibility and record.eligibility.documented_service
    account = raw['eligibility']
    if account:
        account.pop('documented_service')
    checks = dict(payment=(raw['ledger'],lambda:_payment(record.ledger)),
                  eligibility=(account,lambda:_eligibility(record.eligibility)),
                  delivery=(delivery,lambda:dict(status={
                      None:'unverified',False:'conflict',True:'documented'}[delivery])))
    hashes,changes = {},{}
    current = before.get('current',EMPTY).copy()
    for name,(value,compute) in checks.items():
        hashes[name] = canonical_id('oig_'+name,dict(input=value))
        previous = before.get('hashes',{}).get(name,canonical_id('oig_'+name,dict(input=None)))
        if hashes[name]!=previous:
            result = compute()
            changes[name] = dict(before=current[name],after=result)
            current[name] = result
    names = sorted(changes)
    return dict(current=current, hashes=hashes,changes=changes,sections=names,
                questions=[QUESTIONS[name] for name in names])


def _registry(settings):
    location = settings.get('oig_registry_file')
    if not location:
        return settings.get('oig_registry',{})
    try:
        path = Path(location)
        if not path.is_absolute() or not path.is_file() or path.is_symlink():
            return {}
        with path.open('rb') as stream:
            data = stream.read(16*1024**2+1)
        if len(data)<=16*1024**2:
            obj=json.loads(data)
            if isinstance(obj,dict):
                return obj
    except (OSError,ValueError,TypeError,RecursionError):
        pass
    return {}


def _verify(registry,reference,case,person,now,draft):
    try:
        raw = registry[reference]
        if canonical_id('oig_receipt_v1',raw)!=reference:
            raise ValueError('Checksum changed')
        record = Receipt.model_validate(raw)
        pin = case['oig_refs'][-1]
        available = datetime.fromisoformat(record.available_at)
        expiry = datetime.fromisoformat(record.expires_at)
        scope = record.scope
        person.require_scope(scope.model_dump())
        if (record.case_id!=case['case_id'] or record.pin!=pin['bundle_id'] or
                record.classification!=pin['classification'] or not available<=now<expiry or
                scope.dataset!='private' or scope.program!=pin['scope']['program'] or
                scope.cohort!=pin['scope']['cohort'] or scope.provider_role not in pin['roles'] or
                record.period!=[pin['months'][0],pin['months'][-1]] or not draft or
                draft.get('gaps') or any(draft.get(k)!=raw[k] for k in
                    ('payer','account','authority','custodian','period','slot')) or
                not (record.eligibility or record.ledger)):
            raise ValueError('Incompatible edition')
        cutoff = available.astimezone(UTC).date().isoformat()
        if record.ledger:
            _validate_lines(record,pin,cutoff)
        item = record.eligibility
        if item and (item.service_date[:7] not in pin['months'] or item.service_date>cutoff
                or item.role!=scope.provider_role or item.payee!=record.account or
                (item.waiver and item.waiver.end<item.waiver.start)):
            raise ValueError('Incompatible evidence')
        return record
    except (Forbidden,KeyError,ValueError,TypeError,IndexError,OverflowError):
        raise Forbidden('Protected record unavailable or outside approval') from None


def _load(cur,case,person,settings,now):
    cid = case['case_id']
    cur.execute('SELECT slot,body FROM oig_draft WHERE case_id=%s',(cid,))
    drafts = {r['slot']:r['body'] for r in cur.fetchall()}
    registry = _registry(settings)
    cur.execute('SELECT * FROM oig_receipt WHERE case_id=%s ORDER BY version',(cid,))
    rows = cur.fetchall()
    if (rows[-1]['reference'] if rows else None) != case.get('oig_receipt'):
        raise Forbidden('Protected history unavailable')
    for row in rows:
        _verify(registry,row['reference'],case,person,now,drafts.get(row['slot']))
    return registry,drafts,rows


def _access(cur,case,person,settings):
    review_role(person)
    if not case.get('oig_refs') or (person.sub!=case['assignee'] and 'reviewer' not in person.roles):
        raise Forbidden('Active case authority required')
    routing.check_access(cur,settings,case,person)
    resolve_person(settings,person.sub)


def require_current(cur,case,person,settings):
    """Check live authority before release, even after an export was queued."""
    if case.get('oig_receipt'):
        _access(cur,case,person,settings or {})
        _load(cur,case,person,settings or {},datetime.now(UTC))


def history(connection,case_id,actor,*,settings,now=None):
    person = principal(actor)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cur:
        case = get_case(connection,case_id,actor,lock=True)
        _access(cur,case,person,settings)
        _,_,rows = _load(cur,case,person,settings,now or datetime.now(UTC))
        items = [dict(version=r['version'],sequence=r['sequence'],receipt_id=r['reference'],
                      **{k:r['result'][k] for k in ('changes','questions','sections')}) for r in rows]
        return dict(items=items,version=case['version'],case_id=case_id,
                    current=rows[-1]['result']['current'] if rows else EMPTY)


def approved(connection,case_id,actor,*,settings,now=None):
    """Offer opaque references only after validating live scope, edition and assignment."""
    person = principal(actor)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cur:
        case = get_case(connection,case_id,actor,lock=True)
        _access(cur,case,person,settings)
        if case['assignee']!=person.sub or case['state'] not in ('in_review','ready_for_external_review'):
            return []
        registry,drafts,rows = _load(cur,case,person,settings,now or datetime.now(UTC))
        last = rows[-1]['reference'] if rows else None
        choices = []
        for ref,raw in registry.items():
            try:
                record = _verify(registry,ref,case,person,now or datetime.now(UTC),drafts.get(raw['slot']))
            except (Forbidden,KeyError,TypeError):
                continue
            if (record.case_version==case['version'] and record.supersedes==last
                    and record.sequence==len(rows)+1 and (not rows or record.slot==rows[-1]['slot'])):
                choices.append(dict(slot=record.slot,reference=ref,sequence=record.sequence,
                                    kind='correction' if rows else 'initial'))
        return choices


def _record(cur,case,person,query,settings,now):
    _access(cur,case,person,settings)
    if case['assignee']!=person.sub or case['state'] not in ('in_review','ready_for_external_review'):
        raise Forbidden('Active assignee required')
    registry,drafts,rows = _load(cur,case,person,settings,now)
    record = _verify(registry,query.reference,case,person,now,drafts.get(query.slot))
    for row in rows:
        if row['reference']==query.reference:
            return row['ack'] | dict(status='already_received')
    if query.expected_version!=case['version'] or record.case_version!=case['version']:
        raise StaleVersion('Review current case and request before receiving evidence')
    prior = rows[-1] if rows else None
    if (record.sequence!=len(rows)+1 or record.supersedes!=(prior and prior['reference'])
            or prior and (prior['slot']!=record.slot or now<prior['received_at']
                          or datetime.fromisoformat(record.available_at) < datetime.fromisoformat(
                              registry[prior['reference']]['available_at']))):
        raise IdempotencyConflict('Receipt is out of order')
    result = _changes(record,prior['result'] if prior else {})
    if not result['sections']:
        raise IdempotencyConflict('No new evidence')
    entry = reassessment.Edition(source='oig.'+record.slot,sequence=record.sequence,
                                digest=query.reference,findings=result['sections'],
                                source_version=str(record.sequence))
    note = reassessment._note(cur,case,{},person.sub,entry.model_dump(),settings,now,new_material=True)
    if not note or not note['task']:
        raise IdempotencyConflict('Evidence sequence already in use')
    invalidate_round(cur,case)
    cur.execute('UPDATE review_approval SET valid=false WHERE case_id=%s AND valid',(case['case_id'],))
    old = case['version']
    case.update(oig_receipt=query.reference,readiness=None,approval_basis_hash=None,
                state='in_review',version=old+1)
    event(cur,case,person.sub,dict(command_id=str(uuid4()),type='oig_receipt',
        reason='Authorized evidence received for reassessment',parameters={},
        evidence_refs=[case['oig_refs'][-1]['bundle_id']]),old)
    ack = dict(case_id=case['case_id'],version=old+1,status='accepted',receipt_id=query.reference,
               changed=result['sections'],task_id=note['task'])
    cur.execute("""INSERT INTO oig_receipt(case_id,version,slot,sequence,reference,result,ack,received_at)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                (case['case_id'],old+1,record.slot,record.sequence,query.reference,Jsonb(result),
                 Jsonb(ack),now))
    return ack


def receive(connection,case_id,actor,body,*,settings,now=None):
    query = Submission.model_validate(body)
    person = principal(actor)
    now = now or datetime.now(UTC)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cur:
        case = get_case(connection,case_id,actor,lock=True)
        try:
            with connection.transaction():
                return _record(cur,case,person,query,settings,now)
        except (Forbidden,StaleVersion,IdempotencyConflict) as exc:
            failure = exc
            cur.execute('INSERT INTO oig_rejection(case_id,actor,reason,created_at) VALUES(%s,%s,%s,%s)',
                        (case_id,person.sub,exc.code,now))
    raise failure
