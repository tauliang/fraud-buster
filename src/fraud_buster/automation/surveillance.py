"""Watch the atomic publication boundary. Never follow an arbitrary URL."""
from datetime import date
from time import monotonic
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import CatalogReads
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.detection.batch import BatchContext, _load
from fraud_buster.detection.growth import evaluate_growth, month_name, month_index
from fraud_buster.quality.validation import validate_ledger

READY = {'complete', 'empty', 'ineligible', 'shadow'}


def window(groups, subject, end):
    last = month_index(end)
    return [groups[subject].get(month_name(i)) for i in range(last-8,last+1)]


def screen(publication, previous, limit):
    ctx = publication['context']
    batch = BatchContext.model_validate(ctx['batch_context'])
    ledger = validate_ledger(batch.quality_ledger)
    full = publication['evaluation']
    if batch.capability.status != 'available' or full['outcome']=='blocked':
        return 'blocked', {}, {}
    groups, _, _, start, end = _load(ctx['feature_manifest'], batch, ledger, batch.capability.model_dump())
    size = len(groups)*(1+month_index(end)-month_index(start))
    if size > min(limit, batch.max_units):
        return 'partial', {'enumerated':size,'excluded':size}, {}
    if len(full['units']) != size:
        raise ValueError('Incomplete publication')
    counts = dict(full['counts'], evaluated=0, validated=1, received=1)
    cache = {}
    # Compare each affected evaluation to the full dbt/DuckDB publication.
    # Reuse only a digest of the same rule, subject and complete calendar window.
    for unit in full['units']:
        subject = tuple(unit['subject'])
        expected = unit['evaluation']
        last = expected['end_month']
        key = canonical_id('screen_window', dict(subject=list(subject), end=last,
            values=window(groups,subject,last), rule=batch.rule))
        digest = previous.get(key)
        if digest is None:
            digest = canonical_id('result',evaluate_growth(groups[subject],last,batch.rule))
            counts['evaluated'] += 1
        if digest != canonical_id('result',expected) or key in cache:
            raise IntegrityFailure('Incremental result diverged')
        cache[key] = digest
    status = {'completed_with_signals':'complete','completed_without_signals':'empty',
              'not_evaluable':'ineligible'}[full['outcome']]
    return status, counts, dict(windows=cache, start=start, end=end,
        rule=batch.rule['rule_hash'], revisions=ledger['scope']['revision_ids'],
        signals=[s['signal_id'] for s in full['candidates']])


def poll(connection, actor, *, settings):
    person = principal(actor)
    person.require_action('analysis')
    channel = settings['channel']
    if channel not in settings['approved_channels']:
        raise Forbidden('Channel not approved')
    if settings.get('mode')=='paused':
        return {'status':'paused'}
    cutoff = date.fromisoformat(settings['as_of'])
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        cur.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',('watch:'+channel,))
        cur.execute('SELECT * FROM snapshot_channel WHERE channel_name=%s FOR SHARE',(channel,))
        release = cur.fetchone()
        if not release:
            return {'status':'blocked','owner':settings['owner'],'reason':'missing_release'}
        start = monotonic()
        snapshot = release['snapshot_id']
        publication = None
        try:
            publication = CatalogReads(connection).snapshot(snapshot,person)
        except IntegrityFailure:
            pass
        approved = publication and publication['context']['batch_context']['rule']['rule_hash'] in settings.get('approved_rules',[])
        mode = 'live' if approved and settings.get('mode')=='live' else 'shadow'
        if publication is None:
            mode='quarantine'
        key = canonical_id('surveillance',dict(snapshot=snapshot,channel=channel,mode=mode,
                                              policy=settings['revision'],as_of=cutoff))
        cur.execute('SELECT * FROM surveillance_run WHERE event_id=%s',(key,))
        old = cur.fetchone()
        if old and (old['status'] in READY or (old['status']!='retry' and not settings.get('resume'))):
            return receipt(old)
        attempts = 1 if not old or settings.get('resume') else old['attempts']+1
        cur.execute("""SELECT checkpoint FROM surveillance_run WHERE channel=%s AND mode=%s
                       AND status=ANY(%s) ORDER BY updated_at DESC LIMIT 1""",(channel,mode,list(READY)))
        prior = cur.fetchone()
        cache = prior['checkpoint']['windows'] if prior and not settings.get('replay') else {}
        counts, checkpoint, reason = {}, {}, None
        try:
            if not publication:
                raise IntegrityFailure('Manifest unavailable')
            status, counts, checkpoint = screen(publication,cache,settings.get('max_units',100000))
            if status in READY and mode=='shadow':
                status='shadow'
            if status not in READY:
                reason='check_qualification_or_budget'
        except OSError:
            status='retry' if attempts<settings.get('max_attempts',2) else 'exhausted'
            reason='restore_artifacts_then_resume'
        except (IntegrityFailure, KeyError, TypeError, ValueError):
            status, reason='blocked','verify_lineage_schema_and_replay'
        cur.execute("""INSERT INTO surveillance_run
            (event_id,channel,generation,snapshot_id,mode,status,owner,policy,as_of,attempts,reason,counts,checkpoint,elapsed_ms)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT(event_id) DO UPDATE SET status=excluded.status,reason=excluded.reason,
            attempts=excluded.attempts,counts=excluded.counts,checkpoint=excluded.checkpoint,
            elapsed_ms=excluded.elapsed_ms,updated_at=now() RETURNING *""",
            (key,channel,release['generation'],snapshot,mode,status,settings['owner'],settings['revision'],
             cutoff,attempts,reason,Jsonb(counts),Jsonb(checkpoint),int((monotonic()-start)*1000)))
        return receipt(cur.fetchone())


def receipt(row):
    return {k:row[k] for k in ('event_id','status','counts','elapsed_ms','reason','owner','attempts')}
