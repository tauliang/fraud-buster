"""Rebuild eligible internal work from authoritative case state on every sweep."""
from datetime import UTC, datetime, date, time, timedelta
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fraud_buster.api.auth import principal
from fraud_buster.automation.routing import (
    policy, eligible, visible_cases, protected_state, fingerprint, ensure_task, transition, record,
)
from fraud_buster.cases.independent import QUESTION
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import reports, registry
from fraud_buster.playbook.followup import checkpoint
from fraud_buster.playbook.followup_routes import _history


def _end(day):
    return datetime.combine(date.fromisoformat(day),time.max,UTC) if day else None


def _work(cur, case, state, person, now):
    for request in (*case.get('evidence_requests',[]),*state.get('requests',[])):
        deep = 'question_id' in request
        yield dict(kind='protected_request' if deep else 'request',
                   key=request.get('request_id') or request['question_id'],
                   owner=request.get('owner'), due=_end(request.get('due_date')),
                   question=request.get('question') or request['question_id'],
                   action=request['status'], custodian=request.get('custodian'),
                   start=request.get('created_at'), next_step=request.get('next_step') or 'Review the record request',
                   complete=request['status'] in ('resolved','received'),
                   blocked=request['status'] in ('unavailable','blocked') or request.get('conflict'))
    for item in state.get('milestones',[]):
        if item.get('due'):
            yield dict(kind='milestone',key=item['day'],owner=case['assignee'],question=item['task'],
                       due=_end(item['due']),complete=item['done'],action='Sponsor milestone',
                       next_step='Record progress against the approved plan')
    cur.execute("""SELECT round_id,disclosed_at,material->'evidence_requests' AS requests,
                   case_worklist_scopes(material) AS scopes FROM independent_round
                   WHERE case_id=%s AND disclosed_at IS NOT NULL""",(case['case_id'],))
    for row in cur.fetchall():
        for scope in row['scopes']:
            person.require_scope(scope)
        rid = str(row['round_id'])
        history = _history(cur,rid,person)
        anchor = row['disclosed_at'].astimezone(UTC)
        questions = {r['request_id']:r['question'] for r in row['requests'] or []} or {'case':QUESTION}
        for days in (90,180):
            frame = checkpoint(questions,history,anchor,now,days)
            for question in frame['items']:
                yield dict(kind='checkpoint', key=[rid,question['question_id'],days],
                           owner=case['assignee'], question=question['question'], round_id=rid,
                           due=anchor+timedelta(days=days),start=anchor.isoformat(),
                           complete=now>=anchor+timedelta(days=days) and question['outcome'] not in ('pending','unresolved'),
                           scopes=row['scopes']+[e['finding'].scope.model_dump() for e in history],
                           action=f'Day {days} · '+question['outcome'],next_step='Review evidence available and received by cutoff')
    disclosed = [r for r in state.get('reviews',[]) if r['disclosed_at']]
    if disclosed:
        for review, summary in zip(disclosed,reports.followup(state,now),strict=True):
            for point in summary['checkpoints'][:2]:
                yield dict(kind='line_checkpoint',key=[review['round_id'],point['days']],
                           owner=case['assignee'],question=review['line_id'],round_id=review['round_id'],
                           due=datetime.fromisoformat(point['due_at']),start=summary['disclosed_at'],
                           complete=point['status']=='completed',action=f"Day {point['days']} · {point['status']}",
                           next_step='Review this line at its original disclosure cutoff')


def _recipient(settings, case, state, work, account):
    eligible(settings,case,state,account)
    row = next(r for r in policy(settings)['roster'] if r['sub']==account)
    for scope in work.get('scopes',[]):
        principal(row).require_scope(scope)
    return account


def _status(work, now):
    if work.get('complete'):
        return 'completed'
    if not work.get('owner'):
        return 'unowned'
    if work.get('blocked') or not work['due']:
        return 'blocked'
    if now > work['due']:
        return 'overdue'
    return 'due' if now.date()==work['due'].date() else 'upcoming'


def _monitor(cur,case,state,work,actor,settings,now,counts):
    p = policy(settings)
    kind, due = work['kind'], work['due']
    key = canonical_id('review_deadline',dict(case=case['case_id'],kind=kind,
                                             work=work['key'],policy=p['revision']))
    cur.execute('''SELECT d.*,t.owner,t.binding,t.status AS delivery FROM review_deadline d
                   LEFT JOIN review_task t USING(task_id) WHERE deadline_id=%s''',(key,))
    prior = cur.fetchone()
    if prior and now < prior['last_check']:
        return
    status = _status(work,now)
    missed = prior and prior['missed_at']
    if kind.endswith('checkpoint') and now>=due and status!='completed':
        missed = missed or due
    if missed:
        counts['missed']+=1
        if now>due:
            status = 'overdue'
    counts[status]+=1
    if due and now>due and (not prior or prior['last_check']<due):
        counts['late_checks']+=1
    first = prior['first_check'] if prior else now
    owner = work.get('owner')
    try:
        owner = _recipient(settings,case,state,work,owner)
    except Forbidden:
        owner = _recipient(settings,case,state,work,p['supervisor'])
    task = prior and prior['task_id']
    escalation = prior and prior['escalation_id']
    generation = prior['generation'] if prior else 0
    if task and (prior['owner']!=owner or prior['binding']!=fingerprint(settings,owner)
                 or prior['due_at']!=due or (prior['status']=='completed' and status!='completed')):
        for old in (task,escalation):
            if old:
                transition(cur,old,'superseded',actor,'Task reassigned or rescheduled',now)
        task = escalation = None
        generation += 1
    since = datetime.fromisoformat(work['start']) if work.get('start') else first
    detail = dict(question=work['question'], last_action=work['action'], next_step=work['next_step'],
                  age_days=max(0,(now-since).days), deadline_state=status, custodian=work.get('custodian'),
                  reason='Original disclosure deadline missed' if missed else 'Scheduled internal review')
    if work.get('round_id'):
        detail['round_id']=work['round_id']
    task, created = ensure_task(cur,case,kind,owner,[key,generation],detail,actor,settings,now,due)
    if not created:
        cur.execute('UPDATE review_task SET detail=%s WHERE task_id=%s AND detail<>%s',
                    (Jsonb(detail),task,Jsonb(detail)))
    if status=='completed':
        for old in (task,escalation):
            if old:
                transition(cur,old,'completed',actor,'Recorded work complete',now)
    elif not due or now>=due-timedelta(days=p.get('lead_days',7)):
        event = 'notice_'+status
        cur.execute('SELECT 1 FROM review_task_event WHERE task_id=%s AND action=%s',(task,event))
        if cur.fetchone() or (not created and prior['delivery']=='acknowledged'):
            counts['duplicates']+=1
        else:
            # The private inbox and its event history are the only delivery channels.
            record(cur,task,actor,event,detail['reason'],now)
            counts['notices']+=1
        if due and now>=due+timedelta(hours=p.get('grace_hours',24)) and owner!=p['supervisor']:
            try:
                supervisor = _recipient(settings,case,state,work,p['supervisor'])
                escalation, sent = ensure_task(cur,case,'escalation',supervisor,task,
                    dict(reason='Overdue task owned by '+owner,next_step='Confirm ownership or reassign',
                         question=work['question'],deadline_state=status,
                         **({'round_id':work['round_id']} if kind=='checkpoint' else {})),
                         actor,settings,now,due)
                counts['escalations']+=int(sent)
            except Forbidden:
                counts['delivery_failures']+=1
    cur.execute('''INSERT INTO review_deadline
                   (deadline_id,case_id,policy,first_check,last_check,due_at,missed_at,task_id,escalation_id,generation,status)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (deadline_id) DO UPDATE SET last_check=excluded.last_check,due_at=excluded.due_at,
                   missed_at=excluded.missed_at,task_id=excluded.task_id,escalation_id=excluded.escalation_id,
                   generation=excluded.generation,status=excluded.status''',
                (key,case['case_id'],p['revision'],first,now,due,missed,task,escalation,generation,status))
    counts['monitored']+=1


def _timeouts(cur,case,state,actor,settings,now,counts):
    p=policy(settings)
    cur.execute("""SELECT task_id,owner,due_at FROM review_task WHERE case_id=%s AND kind='handoff'
                   AND status='pending' AND policy=%s""",(case['case_id'],p['revision']))
    for row in cur.fetchall():
        if now>=row['due_at']+timedelta(hours=p.get('grace_hours',24)):
            supervisor=_recipient(settings,case,state,{},p['supervisor'])
            _, sent=ensure_task(cur,case,'escalation',supervisor,row['task_id'],
                dict(reason='Handoff was not acknowledged by '+row['owner'],next_step='Reassign the case'),
                actor,settings,now,row['due_at'])
            transition(cur,row['task_id'],'timed_out',actor,'Handoff grace period elapsed',now)
            counts['escalations']+=int(sent)
        counts['monitored']+=1


def tick(connection,actor,*,settings,now=None):
    now=now or datetime.now(UTC)
    if now.utcoffset() is None:
        raise ValueError('An explicit UTC offset is required')
    now=now.astimezone(UTC)
    person=principal(actor)
    person.require_action('analysis')
    counts=dict.fromkeys(('upcoming','due','overdue','blocked','unowned','completed','monitored',
                          'delivery_failures','duplicates','notices','escalations','late_checks','missed'),0)
    counts['monitoring_pct']=100
    if not policy(settings):
        return counts
    with connection.cursor(row_factory=dict_row) as cur:
        for item in visible_cases(cur,person):
            with connection.transaction():
                try:
                    case=get_case(connection,item['case_id'],actor,lock=True)
                    state=protected_state(cur,case)
                    registry.require_scopes(person,state.get('requests',[]))
                    _timeouts(cur,case,state,person.sub,settings,now,counts)
                    for work in _work(cur,case,state,person,now):
                        try:
                            _monitor(cur,case,state,work,person.sub,settings,now,counts)
                        except Forbidden:
                            counts['delivery_failures']+=1
                except Forbidden:
                    counts['delivery_failures']+=1
    total=counts['monitored']+counts['delivery_failures']
    if total:
        counts['monitoring_pct']=round(100*counts['monitored']/total,2)
    return counts
