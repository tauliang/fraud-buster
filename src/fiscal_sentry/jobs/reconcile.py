"""Trusted recovery of accepted analytical requests with fenced attempt ownership."""
from typing import Literal,Annotated
from uuid import UUID,uuid4,uuid5,NAMESPACE_URL
from pydantic import Field,StrictInt
from psycopg.rows import dict_row
from fiscal_sentry.references.adapters import Strict,Hash,Text
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.contracts.errors import IntegrityFailure,StaleVersion,IdempotencyConflict
from fiscal_sentry.catalog.publication import PublicationManifest,publish_snapshot
from fiscal_sentry.jobs.requests import TERMINAL
from fiscal_sentry.jobs.dispatcher import DISPATCH_FENCE


class Observation(Strict):
    execution_id:Text
    run_key:Hash
    input_hash:Hash
    owner_token:Text
    attempt:Annotated[StrictInt,Field(ge=1)]
    status:Literal['missing','not_started','started','success','failure','canceled']


class Outputs(Strict):
    completion:dict[str,object]|None=None


def _request(cursor,identity):
    UUID(identity)
    cursor.execute('SELECT * FROM analysis_request WHERE request_id=%s FOR UPDATE',(identity,));request=cursor.fetchone()
    if request is None or request['endpoint']!='analysis':raise ValueError('Recovery requires an accepted analytical request')
    return request


def _public(row):
    return {k:str(v) if isinstance(v,UUID) else v for k,v in row.items() if k not in {'lease_until','state','snapshot_id','request_id'}}


def claim_recovery_attempt(connection,run_id:str,lease_seconds=60)->dict[str,object]:
    if type(lease_seconds) is not int or not 1<=lease_seconds<=300:raise ValueError('Recovery lease is outside bounds')
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT pg_try_advisory_xact_lock(%s)',(DISPATCH_FENCE,))
        if not cursor.fetchone()['pg_try_advisory_xact_lock']:raise IdempotencyConflict('Dispatcher submission is still in flight')
        request=_request(cursor,run_id)
        if request['status'] in TERMINAL:raise IdempotencyConflict('Terminal requests cannot claim another writer')
        cursor.execute('SELECT *,lease_until>now() AS live FROM recovery_attempt WHERE request_id=%s FOR UPDATE',(run_id,));existing=cursor.fetchone()
        if existing and existing['state']=='active':
            if not existing['live']:raise StaleVersion('Expiry does not grant takeover; reconcile executor first')
            existing.pop('live');return _public(existing)
        cursor.execute('SELECT run_key FROM request_outbox WHERE request_id=%s FOR UPDATE',(run_id,));cursor.fetchone()
        base=canonical_id('request_run',{'request_id':run_id,'body_hash':request['body_hash']})
        attempt=1 if existing is None else existing['attempt']+1
        key=base if attempt==1 else canonical_id('recovery_attempt_key',{'request_run_key':base,'attempt':attempt})
        inputs=canonical_id('dispatch_inputs',request['resolved']);owner=uuid4();execution=uuid5(NAMESPACE_URL,'fiscal-sentry:'+key)
        cursor.execute('''INSERT INTO recovery_attempt(request_id,attempt,owner_token,input_hash,run_key,execution_id,lease_until,state)
          VALUES (%s,%s,%s,%s,%s,%s,now()+(%s*interval '1 second'),'active')
          ON CONFLICT(request_id) DO UPDATE SET attempt=EXCLUDED.attempt,owner_token=EXCLUDED.owner_token,
          input_hash=EXCLUDED.input_hash,run_key=EXCLUDED.run_key,execution_id=EXCLUDED.execution_id,lease_until=EXCLUDED.lease_until,state='active',snapshot_id=NULL
          RETURNING *''',(run_id,attempt,owner,inputs,key,execution,lease_seconds));row=cursor.fetchone()
        cursor.execute("UPDATE request_outbox SET run_key=%s,status='acked',lease_token=NULL,lease_until=NULL,error_code=NULL WHERE request_id=%s",(key,run_id))
        cursor.execute("UPDATE analysis_request SET status='running',stage='reconciling',execution_id=%s,error_code=NULL WHERE request_id=%s",(str(execution),run_id))
    return _public(row)


def _completion_matches(request,completion):
    try:manifest=PublicationManifest.model_validate(completion).model_dump()
    except ValueError:raise IntegrityFailure('Completion contract is invalid') from None
    context=manifest['context'];run=context['batch_context']['feature_context'];rule=context['batch_context']['rule'];scope=context['count_input']['ledger']['scope']
    expected=request['resolved']
    if (run['revision_ids']!=expected['revision_ids'] or run['reference_ids']!=expected['reference_ids']
        or scope!=request['scope'] or expected['rules']!=[{'rule_id':rule['rule_id'],'rule_hash':rule['rule_hash'],'config_hash':rule['config_hash']}]):
        raise IntegrityFailure('Completion differs from accepted source/scope/rule inputs')
    return manifest


def reconcile_run(connection,run_id:str,executor_state:dict[str,object],artifacts:dict[str,object])->dict[str,object]:
    """run_id is the durable analysis request ID; publication retains its own UUID."""
    state=Observation.model_validate(executor_state);outputs=Outputs.model_validate(artifacts)
    UUID(state.execution_id);UUID(state.owner_token)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        request=_request(cursor,run_id)
        cursor.execute('SELECT *,lease_until>now() AS live FROM recovery_attempt WHERE request_id=%s FOR UPDATE',(run_id,));owner=cursor.fetchone()
        if owner is None or str(owner['owner_token'])!=state.owner_token or owner['attempt']!=state.attempt:raise StaleVersion('Recovery writer no longer owns this attempt')
        if owner['input_hash']!=state.input_hash or state.input_hash!=canonical_id('dispatch_inputs',request['resolved']) or owner['run_key']!=state.run_key or str(owner['execution_id'])!=state.execution_id:raise IntegrityFailure('Executor identity differs from pinned recovery inputs')
        result={'contract_version':1,'run_id':run_id,'attempt':state.attempt,'execution_id':state.execution_id}
        if owner['snapshot_id'] is not None:return result|{'action':'already_published','snapshot_id':owner['snapshot_id']}
        if request['status'] in TERMINAL:return result|{'action':request['status'],'error_code':request['error_code']}
        if not owner['live']:
            if state.status in {'missing','failure','canceled'}:
                cursor.execute("UPDATE recovery_attempt SET state='abandoned' WHERE request_id=%s",(run_id,))
                cursor.execute("UPDATE analysis_request SET stage='retry_required',error_code='executor_unavailable' WHERE request_id=%s",(run_id,))
                return result|{'action':'retry','error_code':'executor_unavailable'}
            return result|{'action':'wait_lease','error_code':'lease_expired'}
        if owner['state']!='active':raise StaleVersion('Recovery attempt is no longer active')
        if request['cancel_requested']:
            # Do not grant another writer while the executor still runs.
            if state.status not in {'missing','success','failure','canceled'}:return result|{'action':'cancel_executor'}
            action='cancelled';error=None
        elif state.status in {'missing','not_started'}:return result|{'action':'await_executor'}
        elif state.status=='started':
            cursor.execute("UPDATE request_outbox SET status='acked',error_code=NULL WHERE request_id=%s",(run_id,))
            cursor.execute("UPDATE analysis_request SET stage='dagster',execution_id=%s WHERE request_id=%s",(state.execution_id,run_id))
            return result|{'action':'attach_existing'}
        elif state.status=='success' and outputs.completion is not None:
            manifest=_completion_matches(request,outputs.completion)
            # Existing publication verifies hashes, source replay and local owner fences.
            published=publish_snapshot(connection,manifest,None,None)
            cursor.execute("UPDATE recovery_attempt SET state='complete',snapshot_id=%s WHERE request_id=%s",(published['snapshot_id'],run_id))
            cursor.execute("UPDATE analysis_request SET status='complete',stage='published',completed_at=now(),error_code=NULL WHERE request_id=%s",(run_id,))
            cursor.execute("UPDATE request_outbox SET status='acked',error_code=NULL WHERE request_id=%s",(run_id,))
            return result|{'action':'resume_publication','snapshot_id':published['snapshot_id'],'activated':False}
        else:action='failed';error='incomplete_build' if state.status=='success' else 'executor_failed'
        cursor.execute('UPDATE recovery_attempt SET state=%s WHERE request_id=%s',(action,run_id))
        cursor.execute('UPDATE analysis_request SET status=%s,stage=%s,error_code=%s,completed_at=now() WHERE request_id=%s',(action,action,error,run_id))
        cursor.execute("UPDATE request_outbox SET status=%s,error_code=%s WHERE request_id=%s",('cancelled' if action=='cancelled' else 'acked',error,run_id))
        return result|{'action':action,'error_code':error}


def renew_recovery_lease(connection,run_id:str,owner_token:str,lease_seconds=60)->bool:
    UUID(run_id);UUID(owner_token)
    if type(lease_seconds) is not int or not 1<=lease_seconds<=300:raise ValueError('Recovery lease is outside bounds')
    with connection.transaction():
        row=connection.execute("""UPDATE recovery_attempt a SET lease_until=now()+(%s*interval '1 second')
          FROM analysis_request r WHERE a.request_id=r.request_id AND a.request_id=%s AND a.owner_token=%s
          AND a.state='active' AND r.status NOT IN ('complete','partial','failed','blocked','cancelled') RETURNING a.request_id""",(lease_seconds,run_id,owner_token)).fetchone()
        if row is None:raise StaleVersion('Recovery heartbeat lost its owner fence')
    return True


def observe_executor(instance,attempt:dict[str,object])->dict[str,object]:
    """Read the actual Dagster run and verify both deterministic identity tags."""
    from dagster import DagsterRunStatus
    values={key:attempt[key] for key in ('execution_id','run_key','input_hash','owner_token','attempt')}
    run=instance.get_run_by_id(values['execution_id'])
    if run is None:return Observation.model_validate(values|{'status':'missing'}).model_dump()
    if run.tags.get('dagster/run_key')!=values['run_key'] or run.tags.get('fiscal_sentry/input_hash')!=values['input_hash']:raise IntegrityFailure('Dagster observation conflicts with resolved request')
    statuses={DagsterRunStatus.NOT_STARTED:'not_started',DagsterRunStatus.QUEUED:'not_started',DagsterRunStatus.STARTING:'started',
      DagsterRunStatus.STARTED:'started',DagsterRunStatus.CANCELING:'started',DagsterRunStatus.SUCCESS:'success',DagsterRunStatus.FAILURE:'failure',DagsterRunStatus.CANCELED:'canceled'}
    if run.status not in statuses:raise ValueError('Unsupported Dagster execution state')
    return Observation.model_validate(values|{'status':statuses[run.status]}).model_dump()
