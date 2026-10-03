"""Registered DuckDB templates with fenced leases and immutable bounded results."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Timer
from time import monotonic
from uuid import uuid4
import hashlib
import json
import duckdb
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fiscal_sentry.api.auth import principal as parse_principal
from fiscal_sentry.api.catalog import CatalogReads,public
from fiscal_sentry.api.read_routes import months
from fiscal_sentry.catalog.publication import _register_artifact
from fiscal_sentry.contracts.errors import FiscalSentryError,IntegrityFailure,CapabilityBlocked
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.jobs.requests import authorized_request,get_request,TERMINAL
from fiscal_sentry.jobs.templates import TEMPLATE_VERSION
from fiscal_sentry.storage.artifacts import commit_artifact,verify_artifact


class Capacity(FiscalSentryError):
    code='capacity_exceeded';http_status=429


def limits(settings):
    fields={'timeout_seconds':('query_timeout_seconds',60),'row_limit':('query_row_limit',10000),
        'byte_limit':('query_output_limit_bytes',100*1024**2)}
    result={}
    for name,(key,ceiling) in fields.items():
        value=settings.get(key,ceiling)
        if type(value) is not int or not 1<=value<=ceiling: raise ValueError('Query bounds exceed the pilot limits')
        result[name]=value
    for key,default in (('analytics_threads',4),('analytics_memory_limit_bytes',256*1024**2),('spill_limit_bytes',256*1024**2)):
        value=settings.get(key,default)
        if type(value) is not int or value<1:raise ValueError('Analytical budgets must be positive integers')
        result[key]=value
    return result


def _plan(connection,row,actor):
    resolved=row['resolved']
    if resolved['template_version']!=TEMPLATE_VERSION: raise CapabilityBlocked('Pinned template version is unsupported')
    payload=CatalogReads(connection).snapshot(resolved['snapshot_id'],actor)
    if canonical_id('publication_manifest',payload)!=resolved['publication_manifest_hash']:
        raise IntegrityFailure('Pinned snapshot manifest differs from accepted request')
    params=resolved['parameters'];template=resolved['template_id']
    if template=='provider_history_detail':
        output=next(o for o in payload['context']['feature_manifest']['outputs'] if o['schema_version']=='hcpcs-monthly-v1')
        artifact={k:output[k] for k in ('contract_version','root','uri','sha256','bytes','state')}
        a,b=months(params['start_month'],params['end_month'])
        statement='''SELECT billing_npi,program,hcpcs,month,lines,cell_count FROM read_parquet(?)
            WHERE billing_npi=? AND month>=? AND month<=? ORDER BY month,hcpcs,billing_npi'''
        values=[str(artifact_path(artifact)),params['npi'],a,b]
    elif template=='contributing_cells':
        catalog=CatalogReads(connection)
        catalog.one('SELECT 1 FROM snapshot_signal WHERE snapshot_id=%s AND signal_id=%s',(resolved['snapshot_id'],params['signal_id']))
        bundle=catalog.one('''SELECT e.payload FROM signal s JOIN evidence_bundle e ON s.evidence_bundle_id=e.bundle_id WHERE s.signal_id=%s''',(params['signal_id'],))['payload']
        artifact=next(f['artifact'] for f in bundle['files'] if f['path']=='lineage/contributing-rows.parquet')
        statement='''SELECT source_revision_id,source_row_id,row_group,row_in_group,physical_ordinal,program,
            billing_npi,servicing_npi,hcpcs,service_month,released_lines,amount_status FROM read_parquet(?)
            ORDER BY source_revision_id,row_group,row_in_group'''
        values=[str(artifact_path(artifact))]
    elif template=='relationship_neighborhood':
        count=payload['context']['count_input'];artifact=count['facts']
        selected=[r['source_row_id'] for r in count['ledger']['row_sets']['selected']['locators']]
        statement='''SELECT billing_npi,servicing_npi,program,sum(released_lines)::BIGINT AS released_lines,
            count(*)::BIGINT AS cells FROM read_parquet(?) WHERE billing_npi=? AND servicing_npi IS NOT NULL
            AND source_row_id IN (SELECT unnest(?)) GROUP BY billing_npi,servicing_npi,program
            ORDER BY servicing_npi,program'''
        values=[str(artifact_path(artifact)),params['npi'],selected]
    else: raise CapabilityBlocked('Query template is unavailable')
    # This is a lower pilot scan budget, separate from result size ceilings.
    if artifact['bytes']>100*1024**2: raise Capacity('Query scan exceeds the pilot budget')
    if not verify_artifact(artifact): raise IntegrityFailure('Pinned query input is unavailable')
    return artifact,statement,values


def _execute(statement,values,budget,folder):
    deadline=monotonic()+budget['timeout_seconds'];expired=Event()
    path=folder/'result.jsonl'; rows=0;total=0;truncated=False
    with duckdb.connect(':memory:',config={'threads':budget.get('analytics_threads',4),'memory_limit':f"{budget.get('analytics_memory_limit_bytes',256*1024**2)}B",
            'temp_directory':str(folder/'spill'),'max_temp_directory_size':f"{budget.get('spill_limit_bytes',256*1024**2)}B",
            'autoinstall_known_extensions':False,'autoload_known_extensions':False}) as connection:
        def timeout(): expired.set();connection.interrupt()
        timer=Timer(budget['timeout_seconds'],timeout);timer.daemon=True;timer.start()
        try:
            cursor=connection.execute(statement,values);columns=[d[0] for d in cursor.description]
            with path.open('wb') as output:
                while True:
                    if expired.is_set() or monotonic()>=deadline: raise TimeoutError
                    value=cursor.fetchone()
                    if value is None: break
                    record=canonical_json(public(dict(zip(columns,value))))+b'\n'
                    if rows>=budget['row_limit'] or total+len(record)>budget['byte_limit']:
                        truncated=True;break
                    output.write(record);total+=len(record);rows+=1
        except duckdb.Error:
            if expired.is_set(): raise TimeoutError from None
            raise
        finally: timer.cancel();timer.join()
    return path,rows,total,truncated


def run_query(connection,identity,principal,settings):
    actor=parse_principal(principal);actor.require_action('query');budget=limits(settings)
    token=uuid4(); started=monotonic()
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        row=authorized_request(connection,actor,identity,True)
        if row['endpoint']!='query': raise ValueError('Request is not a query job')
        if row['status'] in TERMINAL: return get_request(connection,principal,identity)
        cursor.execute('SELECT *,lease_until>now() AS lease_live FROM query_job WHERE request_id=%s FOR UPDATE',(identity,))
        job=cursor.fetchone()
        if job['status']=='running' and job['lease_live']: raise Capacity('Query already has an active worker')
        if row['cancel_requested']:
            cursor.execute("UPDATE query_job SET status='cancelled' WHERE request_id=%s",(identity,))
            cursor.execute("UPDATE analysis_request SET status='cancelled',stage='cancelled',completed_at=now() WHERE request_id=%s",(identity,))
            return get_request(connection,principal,identity)
        cursor.execute("UPDATE query_job SET status='running',lease_token=%s,lease_until=now()+(%s * interval '1 second') WHERE request_id=%s",(token,budget['timeout_seconds']+30,identity))
        cursor.execute("UPDATE analysis_request SET status='running',stage='query' WHERE request_id=%s",(identity,))
        cursor.execute("UPDATE request_outbox SET status='acked' WHERE request_id=%s AND kind='query'",(identity,))
    result=None;error=None;count=None;size=None;truncated=None
    try:
        artifact,statement,values=_plan(connection,row,actor)
        # Validation and integrity reads count toward the wall-clock budget.
        remaining=budget['timeout_seconds']-(monotonic()-started)
        if remaining<=0: raise TimeoutError
        root=Path(settings['artifact_root'])
        with TemporaryDirectory(prefix='query-',dir=root) as temporary:
            path,count,size,truncated=_execute(statement,values,budget|{'timeout_seconds':remaining},Path(temporary))
            result=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())
        status='partial' if truncated else 'complete'
    except (FiscalSentryError,duckdb.Error,OSError,TimeoutError,ValueError) as exc:
        error='query_timeout' if isinstance(exc,TimeoutError) else getattr(exc,'code','query_failed')
        status='failed';result=None;count=None;size=None;truncated=None
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        current=authorized_request(connection,actor,identity,True)
        cursor.execute('SELECT lease_token FROM query_job WHERE request_id=%s FOR UPDATE',(identity,))
        if cursor.fetchone()['lease_token']!=token: raise Capacity('Query worker lease was replaced')
        if current['cancel_requested']: status='cancelled';result=None;count=None;size=None;truncated=None;error=None
        artifact_id=_register_artifact(cursor,result,'query_jsonl') if result else None
        cursor.execute('''UPDATE query_job SET status=%s,result_artifact_id=%s,result_manifest=%s,
            rows=%s,bytes=%s,truncated=%s,limits=%s,error_code=%s WHERE request_id=%s AND lease_token=%s''',
            (status,artifact_id,Jsonb(result) if result else None,count,size,truncated,Jsonb(budget),error,identity,token))
        cursor.execute('''UPDATE analysis_request SET status=%s,stage=%s,error_code=%s,completed_at=now() WHERE request_id=%s''',
            (status,status,error,identity))
    return get_request(connection,principal,identity)


def get_result(connection,identity,principal):
    actor=parse_principal(principal);row=authorized_request(connection,actor,identity)
    actor.require_action('query')
    if row['endpoint']!='query' or row['status'] not in {'complete','partial'}:
        raise CapabilityBlocked('Query result is unavailable in this state')
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT result_manifest,rows,bytes,truncated,limits FROM query_job WHERE request_id=%s',(identity,))
        result=cursor.fetchone()
    artifact=result['result_manifest']
    if not verify_artifact(artifact): raise IntegrityFailure('Published query result is unavailable')
    with artifact_path(artifact).open('rb') as stream: items=[json.loads(line) for line in stream]
    if len(items)!=result['rows']: raise IntegrityFailure('Query result row count differs from its manifest')
    return public(result|{'contract_version':1,'request_id':identity,'snapshot_id':row['resolved']['snapshot_id'],'items':items})
