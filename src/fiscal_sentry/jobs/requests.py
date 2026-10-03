"""Atomic principal/endpoint/key idempotency and fully pinned durable requests."""
from uuid import UUID,uuid4
import json
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fiscal_sentry.api.auth import principal as parse_principal
from fiscal_sentry.api.catalog import CatalogReads,NotFound,public,DATASET_IDS,load_json
from fiscal_sentry.contracts.errors import IdempotencyConflict,Forbidden,CapabilityBlocked
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.jobs.templates import QueryRequest,AnalysisRequest,TEMPLATE_VERSION

TERMINAL={'complete','partial','failed','blocked','cancelled'}


def _resolve(connection,actor,body):
    catalog=CatalogReads(connection)
    if body['endpoint']=='query':
        actor.require_action('query')
        snapshot=catalog.snapshot(body['snapshot_id'],actor)
        scope=snapshot['context']['count_input']['ledger']['scope']
        params=body['parameters']
        if 'signal_id' in params:
            row=catalog.one('SELECT 1 FROM snapshot_signal WHERE snapshot_id=%s AND signal_id=%s',(body['snapshot_id'],params['signal_id']))
        elif params['dataset']!=scope['dataset'] or params['role']!=scope['provider_role']:
            raise Forbidden('Template parameters differ from authorized snapshot scope')
        return body|{'contract_version':1,'scope':scope,'template_version':TEMPLATE_VERSION,
            'publication_manifest_hash':canonical_id('publication_manifest',snapshot)},scope,False
    actor.require_action('analysis')
    revisions=[]
    for revision in body['revision_ids']+body['reference_ids']:
        revisions.append(catalog.one('SELECT revision_id,dataset_id,provenance FROM dataset_revision WHERE revision_id=%s AND integrity_state=\'verified\'',(revision,)))
    primary=[r for r in revisions if r['revision_id'] in body['revision_ids']]
    if {r['dataset_id'] for r in primary}!={DATASET_IDS['hcpcs']}: raise CapabilityBlocked('R001 requires qualified HCPCS revisions')
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','cohort':body['cohort'],'revision_ids':body['revision_ids']}
    actor.require_scope(scope)
    for revision in revisions:
        source=revision['provenance']['scope']
        actor.require_scope({'dataset':next((k for k,v in DATASET_IDS.items() if v==revision['dataset_id']),revision['dataset_id']),'program':source['program'],
            'provider_role':source['role'],'cohort':source.get('cohort',body['cohort'])})
    rules=[]
    for rule in body['rules']:
        row=catalog.one('''SELECT e.payload,e.snapshot_id FROM rule_evaluation e JOIN snapshot s USING(snapshot_id)
            WHERE e.rule_hash=%s AND e.config_hash=%s AND s.state='ready' ORDER BY e.snapshot_id LIMIT 1''',
            (rule['rule_hash'],rule['config_hash']))
        if row['payload']['provenance']['rule_id']!=rule['rule_id']: raise ValueError('Rule identity mismatch')
        completion=catalog.one('SELECT payload FROM snapshot_manifest WHERE snapshot_id=%s',(row['snapshot_id'],))
        full=load_json(completion['payload']['manifest_artifact'])['context']['batch_context']['rule']
        from fiscal_sentry.detection.registry import validate_rule
        validate_rule(full)
        if full['rule_hash']!=rule['rule_hash'] or full['config_hash']!=rule['config_hash']:
            raise ValueError('Pinned rule configuration differs from registered identity')
        rules.append(full)
    return body|{'contract_version':1,'scope':scope,'revisions':revisions,'rule_versions':rules,
        'blocked_reasons':['reference_interpretation_unqualified'] if body['reference_ids'] else []},scope,bool(body['reference_ids'])


def accept_request(connection,principal:dict[str,object],key:str,body:dict[str,object])->dict[str,object]:
    actor=parse_principal(principal)
    if not isinstance(key,str) or not 1<=len(key)<=128 or key.strip()!=key: raise ValueError('Invalid idempotency key')
    if not isinstance(body,dict) or body.get('endpoint') not in {'analysis','query'}: raise ValueError('Unknown request endpoint')
    model=QueryRequest if body['endpoint']=='query' else AnalysisRequest
    normalized=model.model_validate(body).model_dump(); endpoint=normalized['endpoint']
    digest=canonical_id('request_body',normalized)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        lock=canonical_id('idempotency_scope',{'principal':actor.sub,'endpoint':endpoint,'key':key})
        cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(lock[:15],16),))
        cursor.execute('SELECT * FROM analysis_request WHERE principal_id=%s AND endpoint=%s AND idempotency_key=%s',(actor.sub,endpoint,key))
        existing=cursor.fetchone()
        if existing:
            actor.require_action('query' if endpoint=='query' else 'analysis');actor.require_scope(existing['scope'])
            if existing['body_hash']!=digest: raise IdempotencyConflict('Idempotency key was already used for a different request')
            return existing['original_response']
        resolved,scope,blocked=_resolve(connection,actor,normalized)
        identity=str(uuid4()); resolved['request_id']=identity; status='blocked' if blocked else 'queued'
        response={'contract_version':1,'request_id':identity,'status':status,
            'location':('/v1/query-jobs/' if endpoint=='query' else '/v1/analysis-runs/')+identity}
        if blocked: response['reasons']=resolved['blocked_reasons']
        cursor.execute('''INSERT INTO analysis_request(request_id,principal_id,endpoint,idempotency_key,body_hash,body,resolved,scope,original_response,status,stage)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
            (identity,actor.sub,endpoint,key,digest,Jsonb(normalized),Jsonb(resolved),Jsonb(scope),Jsonb(response),status,status))
        cursor.execute('''INSERT INTO request_outbox(request_id,kind,run_key,status) VALUES (%s,%s,%s,%s)''',
            (identity,endpoint,canonical_id('request_run',{'request_id':identity,'body_hash':digest}),'acked' if blocked else 'pending'))
        if endpoint=='query':
            cursor.execute("INSERT INTO query_job(request_id,snapshot_id,template_id,template_version,status) VALUES (%s,%s,%s,%s,'queued')",
                (identity,normalized['snapshot_id'],normalized['template_id'],TEMPLATE_VERSION))
        return response


def authorized_request(connection,actor,identity,lock=False):
    UUID(identity)
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT * FROM analysis_request WHERE request_id=%s'+(' FOR UPDATE' if lock else ''),(identity,))
        row=cursor.fetchone()
    if row is None: raise NotFound('Request is unavailable')
    actor.require_action('read'); actor.require_scope(row['scope'])
    if row['principal_id']!=actor.sub and 'administrator' not in actor.roles: raise Forbidden('Request belongs to another identity')
    return row


def get_request(connection,principal,identity):
    actor=parse_principal(principal);row=authorized_request(connection,actor,identity)
    result={k:row[k] for k in ('status','stage','resolved','cancel_requested','error_code','execution_id')}
    result.update(contract_version=1,request_id=str(row['request_id']))
    if row['endpoint']=='query':
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute('SELECT rows,bytes,truncated,limits,result_manifest FROM query_job WHERE request_id=%s',(identity,))
            result.update(cursor.fetchone())
    return public(result)


def cancel_request(connection,principal,identity):
    actor=parse_principal(principal)
    with connection.transaction():
        row=authorized_request(connection,actor,identity,True)
        actor.require_action('query' if row['endpoint']=='query' else 'analysis')
        if row['status'] in TERMINAL:
            if row['status']!='cancelled': raise IdempotencyConflict('Published or terminal request cannot be cancelled')
        elif row['status']=='queued':
            connection.execute("UPDATE analysis_request SET status='cancelled',stage='cancelled',cancel_requested=true,completed_at=now() WHERE request_id=%s",(identity,))
            connection.execute("UPDATE request_outbox SET status='cancelled' WHERE request_id=%s",(identity,))
            connection.execute("UPDATE query_job SET status='cancelled' WHERE request_id=%s",(identity,))
        else:
            connection.execute('UPDATE analysis_request SET cancel_requested=true WHERE request_id=%s',(identity,))
    return get_request(connection,principal,identity)
