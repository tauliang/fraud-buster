"""One projection over an authorized, versioned operational ledger. No note or opinion text."""
from collections import Counter
from datetime import UTC, datetime, timedelta
import json
from pathlib import Path
import re

from psycopg.rows import dict_row
from pydantic import Field
from psycopg.types.json import Jsonb

from fraud_buster.api.auth import principal
from fraud_buster.automation import evaluation
from fraud_buster.cases.records import Scope, Strict
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive.registry import require_scopes

POLICY = 'operational-summary-v1'
TARGETS = {
    'ingestion': ('Ingestion and validation',100,'Data operations'),
    'screening': ('Fraud screening',100,'Data operations'),
    'consolidation': ('Alert consolidation',95,'Intake lead'),
    'investigation': ('Preliminary investigation',90,'Evidence lead'),
    'hypotheses': ('Hypothesis testing',80,'Evidence lead'),
    'requests': ('Request preparation',95,'Case lead'),
    'deadlines': ('Deadline monitoring',100,'Supervisor'),
    'brief': ('Report preparation',90,'Case lead'),
    'quality': ('Quality assurance',95,'Review lead'),
    'effort': ('Routine analyst effort',70,'Evaluation lead'),
}
DIMENSIONS=('dataset','program','provider_role','cohort')
FINANCE=('source','possible','improper','recovered')


class FinancialRecord(Strict):
    record_id: str=Field(min_length=1,max_length=128)
    category: str=Field(pattern='^(source|possible|improper|recovered)$')
    cents: int=Field(ge=0)
    scopes: list[Scope]=Field(min_length=1)
    verified_at: str
    verified: bool
    final: bool
    evidence_digest: str=Field(pattern='^[a-f0-9]{64}$')
    supersedes: str | None=None


class Reporting(Strict):
    metrics_min_cell: int=Field(default=5,ge=2)
    metrics_stale_hours: int=Field(default=24,ge=1)
    metrics_teams: dict[str,str]=Field(default_factory=dict)
    finance_records: list[FinancialRecord]=Field(default_factory=list)
    evaluation_study: dict | None=None


def load_reporting(env,auth_mode):
    """Optional trusted operator file. No configuration comes from HTTP arguments."""
    if not env.get('FRAUD_BUSTER_METRICS_FILE'):
        return {}
    path=Path(env['FRAUD_BUSTER_METRICS_FILE'])
    if auth_mode!='oidc' or not path.is_absolute() or not path.is_file() or path.stat().st_size>16*1024**2:
        raise ValueError('Reporting requires OIDC and a bounded absolute configuration file')

    def unique(pairs):
        if len(dict(pairs))!=len(pairs):
            raise ValueError('Repeated reporting setting')
        return dict(pairs)

    try:
        options=Reporting.model_validate(json.loads(path.read_bytes(),object_pairs_hook=unique))
        if options.evaluation_study:
            evaluation.evaluate(**options.evaluation_study)
        if any(datetime.fromisoformat(item.verified_at).utcoffset() is None for item in options.finance_records):
            raise ValueError('Missing record time zone')
        return options.model_dump(exclude_unset=True)
    except (ValueError, KeyError, TypeError, IntegrityFailure):
        raise ValueError('Invalid reporting configuration') from None


def _scope(scope):
    return tuple(scope.get(k) for k in DIMENSIONS)


def _allowed(rows, grants):
    return bool(rows) and all(all(_scope(s)) and _scope(s) in grants for s in rows)


def _finance(rows, minimum):
    """Final signed-off records only. Reversals replace a prior amount with zero."""
    entries={}
    for row in rows:
        for item in row.get('verified_finance',[]):
            if (item.get('verified') is not True or item.get('final') is not True or
                    not re.fullmatch('[a-f0-9]{64}',item.get('evidence_digest',''))):
                continue
            key=item['record_id']
            if (not key or item['category'] not in FINANCE or type(item['cents']) is not int or
                    item['cents']<0 or entries.setdefault(key,item)!=item):
                raise IntegrityFailure('Conflicting financial records')
    retired=set()
    for key,item in entries.items():
        prior=item.get('supersedes')
        if prior:
            if prior in retired or prior not in entries or entries[prior]['category']!=item['category']:
                raise IntegrityFailure('Incomplete or branched financial history')
            retired.add(prior)
            seen={key}
            while prior:
                if prior in seen or prior not in entries:
                    raise IntegrityFailure('Invalid correction chain')
                seen.add(prior)
                prior=entries[prior].get('supersedes')
    result={}
    for category in FINANCE:
        amounts=[v['cents'] for k,v in entries.items() if v['category']==category and k not in retired]
        result[category]=sum(amounts) if len(amounts)>=minimum else None
    return result


def _targets(rows, minimum, pilot):
    result={}
    for key,(title,threshold,owner) in TARGETS.items():
        units=[r['metrics'][key] for r in rows if key in r.get('metrics',{})]
        item=dict(title=title,owner=owner,goal=f'{threshold}%',done=None,eligible=None,excluded=None,
                  reason='No eligible observations',status='unmeasured')
        if key=='effort':
            effort=pilot and pilot['effort']
            item.update(goal='70–85%',reason='Matched investigator pilot required')
            if effort and effort['reduction'] is not None:
                item.update(done=effort['manual_minutes']-effort['assisted_minutes'],
                            eligible=effort['manual_minutes'],excluded=pilot['excluded'],
                            status='met' if effort['reduction']>=0.70 else 'missed',
                            reason='Weighted reduction in matched routine minutes')
        elif len(units)>=minimum:
            if any(any(type(v[k]) is not int or v[k]<0 for k in ('eligible','done','excluded'))
                   or v['done']>v['eligible'] for v in units):
                raise IntegrityFailure('Invalid automation denominator')
            counts={k:sum(v[k] for v in units) for k in ('done','eligible','excluded')}
            eligible,done=counts['eligible'],counts['done']
            if minimum==1 or min(done,eligible-done,counts['excluded'])>=minimum:
                item.update(counts)
                if eligible:
                    item.update(reason='Observed coverage only',status='met' if done*100>=threshold*eligible else 'missed')
        if item['done'] is None and minimum>1:
            item['reason']='Unavailable or suppressed'
        result[key]=item
    return result


def dashboard(events, *, now, scopes, leadership=False, min_cell=5, stale_hours=24, pilot=None):
    if (type(min_cell) is not int or min_cell<2 or type(stale_hours) is not int or stale_hours<1
            or now.utcoffset() is None):
        raise ValueError('Invalid disclosure or freshness policy')
    grants={_scope(s) for s in scopes}
    ledger={}
    for event in events:
        if not _allowed(event.get('scopes'),grants) or event['at']>now:
            continue
        if ledger.setdefault(event['event_id'],event)!=event:
            raise IntegrityFailure('Duplicate event has inconsistent values')
    rows=sorted(ledger.values(),key=lambda r:(r['at'],r['event_id']))
    cases={r['case_id']:r for r in rows if r.get('case_id')}
    active=[r for r in cases.values() if r['stage']!='closed']
    closed=[r for r in cases.values() if r['stage']=='closed']
    minimum=min_cell if leadership else 1

    def show(value):
        return value if not leadership or value>=minimum else None

    def hours(time):
        return max(0,round((now-time).total_seconds()/3600,2))

    start=now-timedelta(days=30)
    work=dict(open=show(len(active)),completed=show(len(closed)),
              inflow_30d=show(sum(r.get('started_at',r['at'])>=start for r in cases.values())),
              throughput_30d=show(sum(r['at']>=start for r in closed)),
              unowned=show(sum(not r['owned'] for r in active)),overdue=show(sum(r['overdue'] for r in active)),
              blocked=show(sum(r['blocked'] for r in active)),
              open_questions=show(sum(r['open_questions'] for r in active)),
              teams={} if leadership else dict(Counter(r['team'] for r in active)),
              outcomes={} if leadership else dict(Counter(r.get('outcome') or 'unknown' for r in closed)))
    quality={}
    for key in ('corrections','overturned','unsupported_citations','false_merges','rework','overrides'):
        counts=[r[key] for r in rows if r.get(key) is not None]
        quality[key]=show(sum(counts)) if len(counts)>=minimum else None
    tasks=[] if leadership else [
        dict(case_id=r['case_id'],stage=r['stage'],team=r['team'],overdue=r['overdue'],
             age_hours=hours(r.get('stage_at',r['at'])),owned=r['owned'],blocked=r['blocked'])
        for r in sorted(active,key=lambda r:(not r['overdue'],not r['blocked'],r['at']))[:100]]
    runs=[r for r in rows if r.get('run')]
    last=max((r['at'] for r in runs if r['run'] in ('complete','empty','ineligible','shadow')),default=None)
    lag=hours(last) if last and not leadership else None
    health=dict(last_success=last.isoformat() if lag is not None else None,lag_hours=lag,
                stale=lag>stale_hours if lag is not None else None,
                failures=show(sum(r['run'] in ('blocked','retry','exhausted') for r in runs)) if runs else None,
                retries=show(sum(max(0,r.get('attempts',1)-1) for r in runs)) if runs else None,
                partial=show(sum(r['run']=='partial' for r in runs)) if runs else None)
    # Never expose raw study strata, identities, control losses or a sparse study in a masked report.
    if leadership:
        pilot=None
    cohorts=Counter(r.get('classification') if r.get('classification') in ('historical','synthetic')
                    else 'other' for r in cases.values())
    suppress=leadership and any(0<n<minimum for n in cohorts.values())
    groups={k:None if suppress else show(cohorts[k]) for k in ('historical','synthetic','other')}
    result=dict(policy=POLICY,as_of=now.isoformat(),leadership=leadership,work=work,tasks=tasks,cohorts=groups,
                targets=_targets(rows,minimum,pilot),runs=health,quality=quality,evaluation=pilot,
                finance=_finance(rows,minimum))
    return result|dict(snapshot=canonical_id(POLICY,result))


def _count(done,eligible,excluded=0):
    return dict(done=done,eligible=eligible,excluded=excluded)


def _preparation(snapshot):
    metrics={}
    data=snapshot['payload']
    if (data.get('digest')!=snapshot['digest'] or
            canonical_id('preparation',{k:v for k,v in data.items() if k!='digest'})!=snapshot['digest']):
        raise IntegrityFailure('Invalid operational snapshot')
    for source,name,field in [('packet','investigation','prepared'),('hypotheses','hypotheses','executed'),
                              ('quality','quality','executed'),('brief','brief','prepared')]:
        info=(data.get(source) or {}).get('metrics')
        if info:
            metrics[name]=_count(info[field],info['applicable'],info.get('excluded',0))
    if 'brief' in data and not data['brief']:
        metrics['brief']=_count(0,1)
    drafts=data.get('requests',[])
    metrics['requests']=_count(sum(r['usable'] for r in drafts),len(drafts))
    issues=(data.get('quality') or {}).get('checks',[])
    return dict(metrics=metrics,classification=data['packet'].get('classification'),blocked=any(r['severity']=='blocking' for r in issues),
                open_questions=sum(r['severity']=='gap' for r in issues),
                unsupported_citations=sum(r['code']=='citation' for r in issues) if data.get('quality') else None,
                overrides=len(data['hypotheses'].get('overrides',[])) if data.get('hypotheses') else None)


def _runs(cur, person):
    cur.execute("""SELECT r.event_id,r.status,r.updated_at,r.attempts,r.counts,
                   e.payload->'provenance'->'scope' AS scope
                   FROM surveillance_run r JOIN rule_evaluation e USING(snapshot_id) WHERE mode='live'""")
    for r in cur.fetchall():
        scopes=[r['scope']] if r['scope'] else []
        if not _allowed(scopes,{_scope(s.model_dump()) for s in person.data_scopes}):
            continue
        stats=r['counts']
        metrics=dict(ingestion=_count(int(r['status'] in ('complete','empty','ineligible','blocked')),1))
        if 'enumerated' in stats:
            excluded=stats.get('not_evaluable',0)
            metrics['screening']=_count(stats.get('triggered',0)+stats.get('nontriggered',0),
                                        stats['enumerated']-excluded,excluded)
        yield dict(event_id=r['event_id'],scopes=scopes,at=r['updated_at'],run=r['status'],
                   attempts=r['attempts'],metrics=metrics)


def _cases(cur, person, grants, now, settings):
    cur.execute("""SELECT c.case_id::text AS case_id,c.state,c.assignee,c.disposition,c.version,
                  case_worklist_scopes(c.payload) AS scopes,events.*,
                  (SELECT payload->'requests' FROM dive_revision WHERE case_id=c.case_id
                   ORDER BY version DESC LIMIT 1) AS protected
                  FROM review_case c CROSS JOIN LATERAL (
                    SELECT min(occurred_at) AS started_at, max(occurred_at) AS updated_at,
                    max(occurred_at) FILTER (WHERE type IN ('triage','start_review','close','reopen',
                        'return_to_review','approve_readiness')) AS stage_at,
                    count(*) FILTER (WHERE type IN ('return_to_review','reopen')) AS rework,
                    count(*) FILTER (WHERE type='split') AS splits
                    FROM review_event WHERE case_id=c.case_id
                  ) events WHERE %s::jsonb @> case_worklist_scopes(c.payload)""",(Jsonb(grants),))
    allowed={_scope(s) for s in grants}
    team_map=settings.get('metrics_teams',{})
    for row in cur.fetchall():
        try:
            require_scopes(person,row['protected'] or [])
        except Forbidden:
            continue
        cid=row['case_id']
        cur.execute("""SELECT digest,payload FROM automation_packet WHERE case_id=%s
                       ORDER BY version DESC,created_at DESC LIMIT 1""",(cid,))
        latest=cur.fetchone()
        summary=dict(metrics={},blocked=False,open_questions=0)
        if latest:
            facts=latest['payload']['packet']['facts']
            if not all(_allowed(f['scopes'],allowed) for f in facts):
                continue
            summary=_preparation(latest)
        cur.execute("""SELECT count(*) FILTER (WHERE action IN ('created','linked','replay')) AS grouped,
                    count(*) FILTER (WHERE action<>'split') AS total FROM automation_intake
                    WHERE case_id=%s""",(cid,))
        groups=cur.fetchone()
        if groups['total']:
            summary['metrics']['consolidation']=_count(groups['grouped'],groups['total'])
        cur.execute("""SELECT count(*) FILTER (WHERE due_at<=%s) AS due,
                     count(*) FILTER (WHERE due_at<=%s AND first_check<=due_at AND last_check>=due_at
                       AND missed_at IS NULL) AS checked,
                     bool_or(status='overdue' OR (due_at<%s AND status<>'completed')) AS late,
                     bool_or(status='blocked') AS blocked
                     FROM review_deadline WHERE case_id=%s""",(now,now,now,cid))
        due=cur.fetchone()
        summary['metrics']['deadlines']=_count(due['checked'],due['due'])
        summary['blocked'] |= bool(due['blocked'])
        cur.execute("""SELECT sum((payload->>'corrections')::int) AS edits
                     FROM automation_brief_review WHERE case_id=%s""",(cid,))
        edits=cur.fetchone()['edits']
        yield dict(event_id=f"case-{cid}-{row['version']}",case_id=cid,scopes=row['scopes'],
                   at=row['updated_at'],started_at=row['started_at'],stage_at=row['stage_at'] or row['started_at'],
                   stage=row['state'],owned=bool(row['assignee']),outcome=row['disposition'],
                   overdue=bool(due['late']),team=team_map.get(row['assignee'],'General'),
                   corrections=edits,false_merges=row['splits'],rework=row['rework'],**summary)


def fetch(connection,actor,settings,*,leadership=False):
    person=principal(actor)
    person.require_action('analysis')
    grants=[s.model_dump() for s in person.data_scopes]
    study=settings.get('evaluation_study')
    pilot=None
    if not leadership and study and _allowed(study['frozen']['protocol']['scopes'],{_scope(s) for s in grants}):
        pilot=evaluation.evaluate(**study)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cur:
        now=datetime.now(UTC)
        rows=list(_runs(cur,person))+list(_cases(cur,person,grants,now,settings))
        for event in settings.get('finance_records',[]):
            rows.append(dict(event_id='finance-'+event['record_id'],scopes=event['scopes'],
                             at=datetime.fromisoformat(event['verified_at']),verified_finance=[event]))
        report=dashboard(rows,now=now,scopes=grants,leadership=leadership, pilot=pilot,
                         min_cell=settings.get('metrics_min_cell',5),stale_hours=settings.get('metrics_stale_hours',24))
        summary={k:v for k,v in report.items() if k not in ('tasks','evaluation','snapshot')}
        summary['work']={k:v for k,v in report['work'].items() if k!='teams'}
        scope_digest=canonical_id('metrics_scope',dict(grants=sorted(grants,key=_scope)))
        cur.execute("""INSERT INTO automation_dashboard_receipt
                       (snapshot,policy,scopes_digest,as_of,leadership,summary)
                       VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (report['snapshot'],POLICY,scope_digest,now,leadership,Jsonb(summary)))
        return report
