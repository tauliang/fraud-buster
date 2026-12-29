"""Internal assignments and private task discovery. Assignment never grants access."""
from datetime import datetime, UTC, timedelta
from typing import Literal
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.auth import principal
from fraud_buster.cases.independent import independent_review_view, resolve_person
from fraud_buster.cases.service import authorize, get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import registry


def policy(settings):
    value = (settings or {}).get('routing_policy', {})
    if value.get('enabled') is not True:
        return {}
    subjects = [r['sub'] for r in value['roster']]
    if not value.get('revision') or value.get('supervisor') not in subjects or len(set(subjects)) != len(subjects):
        raise ValueError('A versioned roster with unique accounts and a named supervisor is required')
    for key, default in [('handoff_hours',48), ('grace_hours',24), ('lead_days',7)]:
        amount = value.get(key, default)
        if type(amount) is not int or not 0 <= amount <= 8760:
            raise ValueError('Invalid routing interval')
    return value


def fingerprint(settings, sub):
    return canonical_id('task_binding', resolve_person(settings, sub))


def protected_state(cur, case):
    cur.execute('SELECT payload FROM dive_revision WHERE case_id=%s ORDER BY version DESC LIMIT 1',
                (case['case_id'],))
    row = cur.fetchone()
    return row['payload'] if row else {}


def eligible(settings, case, state, sub, *, reviewer=False):
    """Check the authoritative roster, in addition to the caller's actual token."""
    p = policy(settings)
    row = next((r for r in p['roster'] if r['sub']==sub), None)
    if not row or row['available'] is not True or case['case_id'] in row.get('conflicts', []):
        raise Forbidden('Account is unavailable or conflicted')
    person = principal(row)
    if reviewer and 'reviewer' not in person.roles:
        raise Forbidden('Roster does not permit independent review')
    if sub != p['supervisor']:
        review_role(person)
    authorize(person, case)
    registry.require_scopes(person, state.get('requests', []))
    return resolve_person(settings, sub)


def check_access(cur, settings, case, person, *, reviewer=False):
    if not policy(settings):
        return
    state = protected_state(cur, case)
    registry.require_scopes(person, state.get('requests', []))
    return eligible(settings, case, state, person.sub, reviewer=reviewer)


def visible_cases(cur, person):
    person.require_action('read')
    cur.execute("""SELECT payload FROM review_case WHERE %s::jsonb @> case_worklist_scopes(payload)
                   ORDER BY case_id""",(Jsonb([s.model_dump() for s in person.data_scopes]),))
    return [r['payload'] for r in cur.fetchall()]


def transition(cur, task_id, status, actor, reason, now):
    cur.execute('UPDATE review_task SET status=%s WHERE task_id=%s AND status<>%s RETURNING task_id',
                (status, task_id, status))
    if cur.fetchone():
        record(cur, task_id, actor, status, reason, now)


def record(cur, task_id, actor, action, reason, now):
    cur.execute('''INSERT INTO review_task_event(task_id,actor,action,reason,occurred_at)
                   VALUES(%s,%s,%s,%s,%s)''',(task_id,actor,action,reason,now))


def ensure_task(cur, case, kind, owner, key, detail, actor, settings, now, due=None):
    """Insert a single actionable item per policy, recipient and triggering event."""
    revision = policy(settings).get('revision','manual')
    binding = fingerprint(settings, owner)
    identity = canonical_id('review_task', dict(case=case['case_id'],kind=kind,binding=binding,
                                                key=key,policy=revision))
    cur.execute('''INSERT INTO review_task(task_id,case_id,kind,owner,binding,policy,created_at,due_at,detail)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING task_id''',
                (identity,case['case_id'],kind,owner,binding,revision,now,due,Jsonb(detail)))
    created = bool(cur.fetchone())
    if created:
        record(cur, identity, actor, 'created', detail['reason'], now)
    return identity, created


def _rank(cur, settings, case, *, reviewers=False, suggestion=False):
    # Same transaction lock for automatic, manual and claim paths, across cases.
    if not suggestion:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext('fraud_buster_review_capacity'))")
    p = policy(settings)
    state = protected_state(cur, case)
    cur.execute("""SELECT owner FROM review_task WHERE case_id=%s AND kind='handoff'
                   AND status IN ('declined','timed_out') AND policy=%s""",(case['case_id'],p['revision']))
    blocked = {row['owner'] for row in cur.fetchall()}
    cur.execute("""SELECT participants FROM independent_round WHERE case_id=%s AND retired_at IS NULL""",
                (case['case_id'],))
    conflicts = {b['person_id'] for r in [*cur.fetchall(),*state.get('reviews',[])]
                 if not r.get('retired_at') for b in r['participants']}
    if reviewers:
        # Replacing a stale round must allow the other still-eligible reviewer.
        conflicts = {resolve_person(settings,case['assignee'])['person_id']}
    aliases = {}
    for row in p['roster']:
        try:
            pid = resolve_person(settings,row['sub'])['person_id']
            aliases.setdefault(pid,[]).append(row['sub'])
            if row['sub'] in blocked or case['case_id'] in row.get('conflicts',[]):
                conflicts.add(pid)
        except Forbidden:
            continue
    programs = {i['scope']['program'] for i in case['signals']}
    programs.update(s['program'] for k in ('provider_refs','cluster_refs','supplements','oig_refs')
                    for i in case.get(k,[]) for s in i['required_scopes'])
    ranked = []
    for row in p['roster']:
        sub = row['sub']
        if not reviewers and sub == p['supervisor']:
            continue
        try:
            pid = eligible(settings,case,state,sub,reviewer=reviewers)['person_id']
        except Forbidden:
            continue
        if pid in conflicts or sub != min(aliases[pid]):
            continue
        cur.execute("""SELECT count(*) AS load,
                       count(*) FILTER (WHERE payload->>'priority' IN ('urgent','high')) AS urgent
                       FROM review_case WHERE assignee=ANY(%s) AND state<>'closed' AND case_id<>%s""",
                    (aliases[pid],case['case_id']))
        burden = cur.fetchone()
        if reviewers:
            # Count commitments, never who has or has not submitted.
            cur.execute("""SELECT count(*) AS reserved FROM independent_round r
                WHERE r.case_id<>%s AND retired_at IS NULL AND disclosed_at IS NULL
                AND EXISTS (SELECT FROM jsonb_array_elements(r.participants) AS p WHERE p->>'person_id'=%s)""",
                (case['case_id'],pid))
            burden['load'] += cur.fetchone()['reserved']
            cur.execute("""SELECT count(*) AS reserved FROM
                 (SELECT DISTINCT ON (case_id) payload FROM dive_revision WHERE case_id<>%s
                  ORDER BY case_id,version DESC) latest, jsonb_array_elements(payload->'reviews') r
                 WHERE r->>'retired_at' IS NULL AND r->>'disclosed_at' IS NULL AND EXISTS
                 (SELECT FROM jsonb_array_elements(r->'participants') p WHERE p->>'person_id'=%s)""",
                 (case['case_id'],pid))
            burden['load'] += cur.fetchone()['reserved']
        capacity = row.get('capacity',0)
        if type(capacity) is not int or burden['load'] >= capacity:
            continue
        urgency = burden['urgent'] if case.get('priority') in ('high','urgent') else 0
        matches = len(programs.intersection(row.get('programs',[])))
        ranked.append((-matches, urgency, burden['load']/capacity, sub))
    return [entry[-1] for entry in sorted(ranked)]


def check_reviewers(cur, settings, case, accounts):
    if policy(settings) and not set(accounts) <= set(_rank(cur,settings,case,reviewers=True)):
        raise Forbidden('Choose independent reviewers with available capacity')


def check_assignment(cur, settings, case, sub):
    if policy(settings) and sub not in _rank(cur, settings, case):
        raise Forbidden('Assignment requires an eligible person with available capacity')


def _transfer_reassessment(cur, settings, case, actor, now):
    """Keep the immutable edition link and audit both identities on transfer."""
    cur.execute("""SELECT task_id,owner FROM review_task WHERE case_id=%s
                   AND kind IN ('reassessment','proposed_reopening')
                   AND status IN ('pending','paused','acknowledged') FOR UPDATE""",(case['case_id'],))
    for item in cur.fetchall():
        owner=case['assignee']
        if not owner:
            transition(cur,item['task_id'],'paused',actor,'Waiting for assignment',now)
            continue
        binding=fingerprint(settings,owner)
        cur.execute("""UPDATE review_task SET owner=%s,binding=%s,status='pending'
                       WHERE task_id=%s AND (owner<>%s OR binding<>%s OR status='paused') RETURNING task_id""",
                    (owner,binding,item['task_id'],owner,binding))
        if cur.fetchone():
            record(cur,item['task_id'],actor,'reassigned',f"{item['owner']} → {owner}",now)


def handoff(cur, settings, case, actor, reason):
    p = policy(settings)
    now = (settings or {}).get('routing_clock', lambda: datetime.now(UTC))()
    _transfer_reassessment(cur,settings,case,actor,now)
    if not p:
        return
    cur.execute("""SELECT task_id FROM review_task WHERE case_id=%s AND kind IN ('handoff','routing_exception')
                   AND status IN ('pending','paused','acknowledged')""",(case['case_id'],))
    for row in cur.fetchall():
        transition(cur,row['task_id'],'superseded',actor,'Ownership changed',now)
    if not case['assignee']:
        return
    due = now + timedelta(hours=p.get('handoff_hours',48))
    questions = [dict(question=r['question'],due_date=r.get('due_date'))
                 for r in case.get('evidence_requests',[]) if r['status']!='resolved']
    refs = [r['bundle_id'] for k in ('signals','cluster_refs','provider_refs','oig_refs') for r in case.get(k,[])]
    refs.extend(r['supplement_id'] for r in case.get('supplements',[]))
    detail = dict(reason=reason, next_owner=case['assignee'], source_version=case['version'],
                  questions=questions, evidence_refs=refs, next_step='Review the handoff and accept or decline')
    return ensure_task(cur,case,'handoff',case['assignee'],case['version'],detail,actor,settings,now,due)[0]


def _change(connection, case, actor, owner, reason, settings):
    from fraud_buster.cases.commands import apply_command
    return apply_command(connection,case['case_id'],actor,
        dict(command_id=str(uuid4()),type='assign' if owner else 'unassign',expected_version=case['version'],
             parameters=dict(assignee=owner) if owner else {},reason=reason),settings=settings)


def route(connection, case_id, actor, *, settings, now=None, override=None, reason=None):
    p = policy(settings)
    now = now or datetime.now(UTC)
    if not p:
        return dict(status='disabled',owner=None,version=None)
    person = principal(actor)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        case = get_case(connection,case_id,actor,lock=True)
        if 'administrator' not in person.roles and person.sub != case['assignee']:
            raise Forbidden('Only the assigned analyst or a scoped administrator may route work')
        state = protected_state(cur,case)
        registry.require_scopes(person,state.get('requests',[]))
        result = dict(owner=case['assignee'],version=case['version'])
        if case['state']=='closed':
            return result | dict(status='closed')
        if override and not (reason or '').strip():
            raise ValueError('An override requires an explanation')
        candidates = _rank(cur,settings,case)
        if override and override not in candidates:
            raise Forbidden('Override target is ineligible')
        if case['assignee'] in candidates and override in (None, case['assignee']):
            return result | dict(status='existing')
        cur.execute("""SELECT task_id FROM review_task WHERE case_id=%s AND kind='handoff' AND status='pending'""",
                    (case_id,))
        for row in cur.fetchall():
            transition(cur,row['task_id'],'paused',person.sub,'Assignment requires revalidation',now)
        if not candidates:
            owner = p['supervisor']
            eligible(settings,case,state,owner)
            detail = dict(reason='No eligible analyst after scope, identity, availability, conflict and capacity checks',
                          next_step='Review the roster and reassign to an eligible person')
            task,_ = ensure_task(cur,case,'routing_exception',owner,case['version'],detail,person.sub,settings,now)
            return result | dict(status='exception',owner=owner,task_id=task)
        owner = override or candidates[0]
        note = reason if override else f"Policy {p['revision']}: {case.get('priority','normal')} urgency, program fit and available capacity"
        changed = _change(connection,case,actor,owner,note,settings | dict(routing_clock=lambda:now))
        cur.execute("SELECT task_id FROM review_task WHERE case_id=%s AND kind='handoff' AND status='pending'",(case_id,))
        return dict(status='assigned',owner=owner,version=changed['version'],task_id=cur.fetchone()['task_id'])


def _decisions(connection, case, person, settings, state):
    if 'reviewer' not in person.roles or case['state']=='closed':
        return
    if policy(settings):
        eligible(settings,case,state,person.sub,reviewer=True)
    who = resolve_person(settings,person.sub)
    if case['state']=='in_review' and case.get('readiness'):
        submitter = resolve_person(settings,case['readiness']['submitter'])
        if submitter['person_id'] != who['person_id']:
            yield dict(kind='readiness', next_step='Check the submitted evidence and readiness request')
    if case.get('independent_review'):
        view = independent_review_view(connection,case['case_id'],person.model_dump(),settings=settings,
                                       include_viewer_action=True)
        for row in view['rounds']:
            if row.get('viewer_action'):
                kind = 'first_pass' if row['viewer_action']=='submit' else 'adjudication'
                yield dict(kind=kind,question=row['question'],round_id=row['round_id'])
    if state.get('reviews'):
        from fraud_buster.deep_dive.workspace import operate
        view = operate(connection,case['case_id'],person,settings)
        for row in view['reviews']['rounds']:
            if row['can_vote'] or row['can_adjudicate']:
                yield dict(kind='line_opinion' if row['can_vote'] else 'line_adjudication',
                           question=row['line_id'],round_id=row['round_id'])


def _followup_access(cur, task, case, person, settings):
    """A new protected record can arrive between two sweeps. Recheck on every read."""
    if task['kind'] not in ('checkpoint','escalation'):
        return
    rid=task['detail'].get('round_id')
    if not rid:
        return
    cur.execute("""SELECT case_worklist_scopes(material) AS scopes FROM independent_round
                   WHERE round_id=%s AND case_id=%s""",(rid,case['case_id']))
    row=cur.fetchone()
    if not row or not row['scopes']:
        raise Forbidden('Follow-up scope unavailable')
    cur.execute("SELECT DISTINCT finding->'scope' AS scope FROM followup_evidence WHERE round_id=%s",(rid,))
    grants=[person]
    if policy(settings):
        grants.append(principal(next(r for r in policy(settings)['roster'] if r['sub']==person.sub)))
    for scope in [*row['scopes'],*(e['scope'] for e in cur.fetchall())]:
        if not scope:
            raise Forbidden('Missing follow-up authority')
        for grant in grants:
            grant.require_scope(scope)


def inbox(connection, actor, *, settings):
    person = principal(actor)
    items = []
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        who = fingerprint(settings, person.sub)
        for candidate in visible_cases(cur,person):
            try:
                case=get_case(connection,candidate['case_id'],actor,lock=True)
                state=protected_state(cur,case)
                registry.require_scopes(person,state.get('requests',[]))
                if policy(settings):
                    eligible(settings,case,state,person.sub)
                else:
                    review_role(person)
                base = dict(case_id=case['case_id'],title=case['title'],version=case['version'],
                            priority=case.get('priority','normal'),owner=person.sub,status='pending')
                cur.execute("""SELECT kind, task_id, status, created_at, due_at, detail FROM review_task
                     WHERE case_id=%s AND owner=%s AND binding=%s AND status<>'superseded'""",
                     (case['case_id'],person.sub,who))
                for row in cur.fetchall():
                    if row['kind']=='handoff' and row['status']=='pending' and case['assignee']!=person.sub:
                        continue
                    if row['kind'] in ('reassessment','proposed_reopening') and row['status']=='paused':
                        continue
                    try:
                        _followup_access(cur,row,case,person,settings)
                    except Forbidden:
                        continue
                    detail = row.pop('detail')
                    for field in ('created_at','due_at'):
                        if row[field]:
                            row[field]=row[field].astimezone(UTC).isoformat()
                    items.append(base | detail | row)
                if (policy(settings) and case['assignee']==person.sub and case['state']=='in_review'
                        and not case.get('readiness') and not case.get('independent_review')):
                    choices = _rank(cur,settings,case,reviewers=True,suggestion=True)
                    message = ('Start an independent round with ' + ' and '.join(choices[:2])
                               if len(choices)>=2 else 'Ask the supervisor for eligible independent reviewers')
                    items.append(base | dict(kind='review_selection',next_step=message))
                items.extend(base | d for d in _decisions(connection,case,person,settings,state))
            except Forbidden:
                continue
    rank = {'urgent':0,'high':1,'normal':2,'low':3}
    return sorted(items,key=lambda t:(t['status']!='pending',rank[t['priority']],t.get('due_at') or '~',t['case_id']))


class Answer(BaseModel):
    model_config=ConfigDict(strict=True,extra='forbid')
    action: Literal['accept','decline','acknowledge']
    version: int = Field(ge=1)
    reason: str = Field(default='',max_length=1000)


def respond(connection, task_id, actor, body, *, settings):
    answer = Answer.model_validate(body)
    person = principal(actor)
    now = datetime.now(UTC)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        cur.execute('SELECT case_id FROM review_task WHERE task_id=%s AND owner=%s',(task_id,person.sub))
        item = cur.fetchone()
        if not item:
            raise Forbidden('Task unavailable')
        case = get_case(connection,str(item['case_id']),actor,lock=True)
        check_access(cur,settings,case,person)
        cur.execute('SELECT * FROM review_task WHERE task_id=%s FOR UPDATE',(task_id,))
        task = cur.fetchone()
        if task['owner']!=person.sub or task['binding']!=fingerprint(settings,person.sub):
            raise Forbidden('Task authority changed')
        if not policy(settings):
            review_role(person)
            registry.require_scopes(person,protected_state(cur,case).get('requests',[]))
        _followup_access(cur,task,case,person,settings)
        handing = task['kind']=='handoff'
        if handing == (answer.action=='acknowledge') or (answer.action=='decline' and not answer.reason.strip()):
            raise ValueError('Invalid response or missing decline reason')
        status = {'accept':'accepted','decline':'declined','acknowledge':'acknowledged'}[answer.action]
        if task['status']==status:
            return dict(status=status)
        if task['status']!='pending' or (handing and case['assignee']!=person.sub):
            raise IdempotencyConflict('Task is no longer actionable')
        if case['version']!=answer.version:
            raise StaleVersion('Review the current case before responding')
        transition(cur,task_id,status,person.sub,answer.reason or status,now)
        if status=='declined':
            _change(connection,case,actor,'',answer.reason,settings)
        return dict(status=status)
