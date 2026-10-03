"""Durable PostgreSQL submissions, real bounded DuckDB jobs and dispatch recovery."""
from copy import deepcopy
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
import json
import psycopg
from psycopg import sql
import pytest
from dagster import DagsterInstance, op, job, in_process_executor
from fiscal_sentry.jobs.requests import accept_request, get_request, cancel_request
from fiscal_sentry.jobs.dispatcher import dispatch_once, DagsterLauncher
from fiscal_sentry.jobs.query_worker import run_query, get_result
from fiscal_sentry.contracts.errors import IdempotencyConflict, Forbidden, IntegrityFailure, CapabilityBlocked


def actor(e,roles=None):
    return {'sub':'fictional-analyst','roles':roles or ['analyst'],
        'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}


def query(e,template='provider_history_detail'):
    return {'endpoint':'query','template_id':template,'snapshot_id':e['publication']['snapshot_id'],
        'parameters':{'npi':'1234567893','role':'billing','dataset':'hcpcs','start_month':'2018-01','end_month':'2018-10'}}


def analysis(e):
    rule=e['publication']['context']['batch_context']['rule']
    return {'endpoint':'analysis','revision_ids':e['scope']['revision_ids'],'reference_ids':[],
        'rules':[{'rule_id':'R001','rule_hash':rule['rule_hash'],'config_hash':rule['config_hash']}],
        'cohort':e['scope']['cohort']}


def test_idempotency_dispatch_and_query_bounds(api_env):
    e=api_env;db=e['db']; who=actor(e); body=query(e)
    first=accept_request(db,who,'query-1',body)
    assert first['request_id']==accept_request(db,who,'query-1',body)['request_id']
    changed=deepcopy(body);changed['parameters']['end_month']='2018-09'
    with pytest.raises(IdempotencyConflict): accept_request(db,who,'query-1',changed)
    result=run_query(db,first['request_id'],who,e['settings']|{'query_row_limit':3})
    assert result['status']=='partial' and result['truncated'] is True
    assert result['rows']==3 and result['limits']['row_limit']==3
    content=get_result(db,first['request_id'],who)
    assert [r['lines'] for r in content['items']]==[20,22,24]
    assert db.execute('SELECT count(*) FROM analysis_request').fetchone()[0]==1


def test_repeated_execution(api_env):
    e=api_env; who=actor(e);db=e['db'];req=accept_request(db,who,'q-repeat',query(e))
    first=run_query(db,req['request_id'],who,e['settings'])
    assert first==run_query(db,req['request_id'],who,e['settings'])
    assert accept_request(db,who,'q-repeat',query(e))==req
    assert db.execute('SELECT count(*) FROM query_job').fetchone()[0]==1
    assert first['rows']==10 and first['status']=='complete'


def test_changed_input_version(api_env):
    e=api_env;db=e['db'];body=query(e); who=actor(e)
    original=accept_request(db,who,'versions',body)
    changed=body|{'snapshot_id':e['clean']['snapshot_id']}
    with pytest.raises(IdempotencyConflict): accept_request(db,who,'versions',changed)
    other=accept_request(db,who,'versions-new',changed)
    assert original['request_id']!=other['request_id']
    assert get_request(db,who,original['request_id'])['resolved']['snapshot_id']==body['snapshot_id']


def test_partial_failure_is_visible(api_env):
    from fiscal_sentry.features.monthly import artifact_path
    e=api_env; db=e['db'];who=actor(e);req=accept_request(db,who,'failure',query(e))
    payload=e['publication']['context']['feature_manifest']['outputs'][0]
    path=artifact_path(payload);original=path.read_bytes()
    try:
        path.unlink()
        r=run_query(db,req['request_id'],who,e['settings'])
        assert r['status']=='failed' and r['error_code']=='integrity_failure'
        assert r['rows'] is None and r['result_manifest'] is None
    finally: path.write_bytes(original)
    assert run_query(db,req['request_id'],who,e['settings'])['status']=='failed'
    with pytest.raises(CapabilityBlocked): get_result(db,req['request_id'],who)


def test_acceptance_rolls_back_with_caller_transaction(api_env):
    e=api_env;db=e['db']
    with pytest.raises(RuntimeError):
        with db.transaction():
            accept_request(db,actor(e),'rolled-back',query(e))
            raise RuntimeError('synthetic connection loss before commit')
    assert db.execute('SELECT count(*) FROM analysis_request').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM request_outbox').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM query_job').fetchone()[0]==0


def test_concurrent_idempotency_uses_postgresql(api_env):
    e=api_env;db=e['db']; schema=db.execute('SELECT current_schema()').fetchone()[0]
    def submit(_):
        with psycopg.connect(db.info.dsn,autocommit=True) as c:
            c.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
            return accept_request(c,actor(e),'race',query(e))
    with ThreadPoolExecutor(max_workers=2) as pool: rows=list(pool.map(submit,range(2)))
    assert rows[0]==rows[1]
    assert db.execute('SELECT count(*) FROM request_outbox').fetchone()[0]==1


def test_analysis_dispatch_reconciles_lost_ack(api_env):
    from dagster import DagsterRunStatus
    e=api_env;db=e['db']; who=actor(e,['administrator']); req=accept_request(db,who,'analysis',analysis(e))
    @op
    def synthetic_op(): return 1
    @job(executor_def=in_process_executor)
    def synthetic_job(): synthetic_op()
    with DagsterInstance.ephemeral() as instance:
        # Execute the actual Dagster job locally in place of an external daemon.
        from dagster._core.execution.api import execute_run
        from dagster._core.definitions.job_base import InMemoryJob
        def submit(run): execute_run(InMemoryJob(synthetic_job),run,instance,raise_on_error=True)
        launcher=DagsterLauncher(instance,synthetic_job,lambda resolved:{},submit)
        class LoseAck:
            def ensure_run(self,key,resolved):
                launcher.ensure_run(key,resolved)
                raise ConnectionError('synthetic lost acknowledgment')
        first=dispatch_once(db,LoseAck())
        assert first['status']=='retryable' and first['error_code']=='dispatch_unavailable'
        second=dispatch_once(db,launcher)
        assert second['status']=='dispatched'
        assert len(instance.get_runs())==1
        assert instance.get_runs()[0].status==DagsterRunStatus.SUCCESS
        assert dispatch_once(db,launcher)['status']=='idle'
        assert get_request(db,who,req['request_id'])['status']=='dispatched'


def test_pending_and_running_cancellation_boundaries(api_env):
    e=api_env;db=e['db']; who=actor(e)
    first=accept_request(db,who,'cancel-pending',query(e))
    assert cancel_request(db,who,first['request_id'])['status']=='cancelled'
    assert run_query(db,first['request_id'],who,e['settings'])['status']=='cancelled'
    second=accept_request(db,who,'cancel-running',query(e))
    db.execute("UPDATE analysis_request SET status='running' WHERE request_id=%s",(second['request_id'],))
    db.execute("UPDATE query_job SET status='running',lease_token=%s,lease_until=now()-interval '1 second' WHERE request_id=%s",(uuid4(),second['request_id']))
    assert cancel_request(db,who,second['request_id'])['cancel_requested'] is True
    assert run_query(db,second['request_id'],who,e['settings'])['status']=='cancelled'
    assert get_request(db,who,second['request_id'])['rows'] is None


def test_result_access_is_checked_again(api_env):
    e=api_env;db=e['db'];req=accept_request(db,actor(e),'scope',query(e))
    run_query(db,req['request_id'],actor(e),e['settings'])
    denied=actor(e)|{'data_scopes':[]}
    with pytest.raises(Forbidden): get_result(db,req['request_id'],denied)
    with pytest.raises(Forbidden): cancel_request(db,denied,req['request_id'])
    stranger=actor(e)|{'sub':'another-analyst'}
    with pytest.raises(Forbidden): get_result(db,req['request_id'],stranger)
    with pytest.raises(IdempotencyConflict): cancel_request(db,actor(e),req['request_id'])


@pytest.mark.parametrize('mutate',[lambda b:b|{'sql':'SELECT * FROM signal'},lambda b:b|{'actor':'admin'},
    lambda b:b|{'template_id':'arbitrary_sql'},lambda b:b|{'snapshot_id':'latest'},
    lambda b:b|{'parameters':b['parameters']|{'npi':"1234567893'; DROP TABLE signal;--"}},
    lambda b:b|{'parameters':b['parameters']|{'row_limit':100000000}}])
def test_unregistered_and_injection_requests_have_no_side_effect(api_env,mutate):
    e=api_env
    with pytest.raises((ValueError,CapabilityBlocked)): accept_request(e['db'],actor(e),'invalid',mutate(query(e)))
    assert e['db'].execute('SELECT count(*) FROM analysis_request').fetchone()[0]==0
    assert e['db'].execute('SELECT count(*) FROM signal').fetchone()[0]==2


def test_query_templates_retain_physical_scope(api_env):
    e=api_env;db=e['db'];who=actor(e); signal=e['publication']['bundles'][0]['signal_id']
    cells=query(e,'contributing_cells')|{'parameters':{'signal_id':signal}}
    req=accept_request(db,who,'cells',cells); result=run_query(db,req['request_id'],who,e['settings'])
    assert result['status']=='complete' and result['rows']==9
    row=get_result(db,req['request_id'],who)['items'][0]
    assert row['source_revision_id']==e['scope']['revision_ids'][0] and row['program']=='Medicaid'
    neighbors=query(e,'relationship_neighborhood')|{'parameters':{'npi':'1234567893','role':'billing','dataset':'hcpcs'}}
    req=accept_request(db,who,'neighbors',neighbors)
    assert run_query(db,req['request_id'],who,e['settings'])['rows']==1
    row=get_result(db,req['request_id'],who)['items'][0]
    assert row['servicing_npi']=='1000000004' and row['released_lines']==701


def test_http_submission_survives_browser_disconnect(api_env):
    e=api_env;c=e['client'];body=query(e);body.pop('endpoint')
    r=c.post('/v1/query-jobs',json=body,headers={'Idempotency-Key':'browser-1'})
    assert r.status_code==202 and r.headers['Location'].startswith('/v1/query-jobs/')
    identity=r.json()['request_id']
    assert c.post('/v1/query-jobs',json=body,headers={'Idempotency-Key':'browser-1'}).json()==r.json()
    c.close()
    assert run_query(e['db'],identity,actor(e),e['settings'])['status']=='complete'
    assert get_result(e['db'],identity,actor(e))['rows']==10


def test_http_auth_and_unknown_write_fields(api_env):
    e=api_env;c=e['client'];body=query(e);body.pop('endpoint')
    assert c.post('/v1/query-jobs',json=body).status_code==400
    assert c.post('/v1/query-jobs',json=body|{'actor':'administrator'},headers={'Idempotency-Key':'bad'}).status_code==400
    r=c.post('/v1/query-jobs',json=body,headers={'Idempotency-Key':'accepted'})
    assert r.status_code==202
    assert c.get(r.headers['Location']).json()['status']=='queued'
    assert c.get(r.headers['Location']+'/result').status_code==422
    assert c.post(r.headers['Location']+'/cancel',json={'actor':'someone'}).status_code==400
    assert c.post(r.headers['Location']+'/cancel').json()['status']=='cancelled'
    e['client'].headers['Authorization']='Bearer '+e['token'](data_scopes=[])
    assert c.get(r.headers['Location']).status_code==403


def test_operator_bounds_cannot_be_raised(api_env):
    e=api_env;req=accept_request(e['db'],actor(e),'bounds',query(e))
    for limits in ({'query_timeout_seconds':61},{'query_row_limit':10001},{'query_output_limit_bytes':100*1024**2+1}):
        with pytest.raises(ValueError): run_query(e['db'],req['request_id'],actor(e),e['settings']|limits)
    result=run_query(e['db'],req['request_id'],actor(e),e['settings']|{'query_output_limit_bytes':200})
    assert result['status']=='partial' and result['bytes']<=200 and result['truncated'] is True


def test_timeout_is_a_visible_failure(api_env,monkeypatch):
    import time
    from fiscal_sentry.jobs import query_worker
    e=api_env;db=e['db'];who=actor(e);req=accept_request(db,who,'timeout',query(e))
    # Clock is the external dependency: after input validation its deadline has
    # passed. No asserted outcome is provided by a fake job/query implementation.
    values=iter([0.0,2.0])
    monkeypatch.setattr(query_worker,'monotonic',lambda:next(values))
    result=run_query(db,req['request_id'],who,e['settings']|{'query_timeout_seconds':1})
    assert result['status']=='failed' and result['error_code']=='query_timeout'
    assert result['rows'] is None


def test_worker_lease_is_exclusive(api_env):
    from fiscal_sentry.jobs.query_worker import Capacity
    e=api_env;db=e['db'];who=actor(e);req=accept_request(db,who,'lease',query(e))
    db.execute("UPDATE analysis_request SET status='running' WHERE request_id=%s",(req['request_id'],))
    db.execute("UPDATE query_job SET status='running',lease_token=%s,lease_until=now()+interval '1 minute' WHERE request_id=%s",(uuid4(),req['request_id']))
    with pytest.raises(Capacity): run_query(db,req['request_id'],who,e['settings'])


def test_result_and_accepted_inputs_are_immutable(api_env):
    e=api_env;db=e['db'];who=actor(e);req=accept_request(db,who,'immutable',query(e))
    result=run_query(db,req['request_id'],who,e['settings'])
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("UPDATE query_job SET rows=0 WHERE request_id=%s",(req['request_id'],))
    with pytest.raises(psycopg.errors.CheckViolation):
        db.execute("UPDATE analysis_request SET resolved='{}'::jsonb WHERE request_id=%s",(req['request_id'],))
    assert get_result(db,req['request_id'],who)['rows']==10


def test_pending_analysis_cancel_does_not_launch(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'cancel-analysis',analysis(e))
    assert cancel_request(db,who,req['request_id'])['status']=='cancelled'
    assert dispatch_once(db,None)['status']=='idle'


def test_analysis_requires_execution_role_and_data_scope(api_env):
    e=api_env;db=e['db']
    with pytest.raises(Forbidden): accept_request(db,actor(e),'analysis-denied',analysis(e))
    with pytest.raises(Forbidden): accept_request(db,actor(e,['administrator'])|{'data_scopes':[]},'analysis-denied',analysis(e))
    body=analysis(e);body['rules'][0]['config_hash']='f'*64
    from fiscal_sentry.api.catalog import NotFound
    with pytest.raises(NotFound): accept_request(db,actor(e,['administrator']),'unknown-config',body)


def test_inflight_dispatch_cancellation_is_a_safe_boundary(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'inflight',analysis(e))
    class CancelDuringSubmission:
        def ensure_run(self,key,resolved):
            response=cancel_request(db,who,req['request_id'])
            assert response['status']=='dispatched' and response['cancel_requested'] is True
            return 'external-running-id'
    outcome=dispatch_once(db,CancelDuringSubmission())
    assert outcome['status']=='dispatched'
    assert get_request(db,who,req['request_id'])['cancel_requested'] is True


def test_dispatch_identity_conflict_is_terminal(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'conflict',analysis(e))
    class Conflict:
        def ensure_run(self,key,resolved): raise IntegrityFailure('Pinned execution identity differs')
    response=dispatch_once(db,Conflict())
    assert response['status']=='failed' and response['error_code']=='integrity_failure'
    assert get_request(db,who,req['request_id'])['status']=='failed'
    assert dispatch_once(db,Conflict())['status']=='idle'


def test_running_cancellation_discards_unpublished_result(api_env,monkeypatch):
    from threading import Event
    from fiscal_sentry.jobs import query_worker
    e=api_env;db=e['db'];who=actor(e);req=accept_request(db,who,'safe-publish',query(e))
    schema=db.execute('SELECT current_schema()').fetchone()[0]
    ready=Event();resume=Event();real_commit=query_worker.commit_artifact
    def delayed_storage(*args):
        manifest=real_commit(*args)
        ready.set()
        assert resume.wait(10)
        return manifest
    monkeypatch.setattr(query_worker,'commit_artifact',delayed_storage)
    def work():
        with psycopg.connect(db.info.dsn,autocommit=True) as c:
            c.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
            return run_query(c,req['request_id'],who,e['settings'])
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(work)
        try:
            assert ready.wait(10)
            assert cancel_request(db,who,req['request_id'])['cancel_requested'] is True
        finally: resume.set()
        assert future.result()['status']=='cancelled'
    assert get_request(db,who,req['request_id'])['result_manifest'] is None


def test_reference_analysis_is_accepted_but_blocked(api_env,tmp_path):
    from fiscal_sentry.catalog.revisions import register_revision
    from fiscal_sentry.storage.artifacts import commit_artifact
    import hashlib
    import pyarrow as pa
    import pyarrow.parquet as pq
    e=api_env;db=e['db'];who=actor(e,['administrator'])
    staged=tmp_path/'reference.parquet';pq.write_table(pa.table({'NPI':['1234567893']}),staged)
    raw=commit_artifact(staged,e['settings']['artifact_root'],hashlib.sha256(staged.read_bytes()).hexdigest())
    ref=register_revision(db,{'dataset_id':'medicaid-provider-enrollment-segments','artifact_hash':raw['sha256'],
        'artifact_uri':raw['uri'],'observed_bytes':raw['bytes'],'expected_bytes':raw['bytes'],'format':'parquet',
        'release_label':'synthetic','schema_hash':'a'*64,'schema_version':'1','mapping_version':'1',
        'manifest_uri':raw['uri'],'integrity_state':'verified','source_dates':{},'observed_at':datetime.now(timezone.utc),
        'scope':{'program':'Medicaid','role':'provider','cohort':'fictional'}})
    who['data_scopes'].append({'dataset':'enrollment','program':'Medicaid','provider_role':'provider','cohort':'fictional'})
    body=analysis(e)|{'reference_ids':[ref['revision_id']]}
    response=accept_request(db,who,'reference-blocked',body)
    assert response['status']=='blocked' and response['reasons']==['reference_interpretation_unqualified']
    assert dispatch_once(db,None)['status']=='idle'
    assert get_request(db,who,response['request_id'])['status']=='blocked'


def test_analysis_pins_full_configuration(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'full-config',analysis(e))
    resolved=get_request(db,who,req['request_id'])['resolved']
    assert resolved['rule_versions'][0]['config']['minimum_lines']==100
    assert resolved['rule_versions'][0]['config']['ratio_multiplier']=='4'
    assert resolved['request_id']==req['request_id']


def test_dagster_run_cannot_reuse_changed_inputs(api_env):
    @op
    def tiny(): return 1
    @job(executor_def=in_process_executor)
    def tiny_job(): tiny()
    with DagsterInstance.ephemeral() as instance:
        launcher=DagsterLauncher(instance,tiny_job,lambda inputs:{},lambda run:None)
        launcher.ensure_run('a'*64,{'version':1})
        with pytest.raises(IntegrityFailure): launcher.ensure_run('a'*64,{'version':2})
        assert len(instance.get_runs())==1


def test_stale_dispatch_cannot_ack_replaced_lease(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'fenced-dispatch',analysis(e))
    class Replaced:
        def ensure_run(self,key,resolved):
            db.execute('UPDATE request_outbox SET lease_token=%s WHERE request_id=%s',(uuid4(),req['request_id']))
            return 'same-effective-run'
    assert dispatch_once(db,Replaced())['status']=='lease_lost'
    assert db.execute('SELECT status FROM request_outbox WHERE request_id=%s',(req['request_id'],)).fetchone()[0]=='leased'


def test_cancelled_retry_does_not_launch_again(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'cancelled-retry',analysis(e))
    class Unavailable:
        def ensure_run(self,key,resolved): raise ConnectionError('Unavailable')
        def cancel_run(self,key,resolved): return True
    assert dispatch_once(db,Unavailable())['status']=='retryable'
    assert cancel_request(db,who,req['request_id'])['cancel_requested'] is True
    assert dispatch_once(db,Unavailable())['status']=='cancelled'


def test_query_execution_is_interrupted_at_deadline(tmp_path):
    from fiscal_sentry.jobs.query_worker import _execute
    # The bounded executor, not DuckDB's API alone, schedules cancellation and
    # translates an interrupted scan into the service's timeout outcome.
    with pytest.raises(TimeoutError):
        _execute('SELECT sum(i::HUGEINT) FROM range(10000000000) t(i)',[],
            {'timeout_seconds':0.01,'row_limit':1,'byte_limit':1000},tmp_path)


def test_published_result_integrity_failure_is_visible(api_env):
    from fiscal_sentry.features.monthly import artifact_path
    e=api_env;db=e['db'];who=actor(e);req=accept_request(db,who,'result-integrity',query(e))
    run_query(db,req['request_id'],who,e['settings'])
    manifest=db.execute('SELECT result_manifest FROM query_job WHERE request_id=%s',(req['request_id'],)).fetchone()[0]
    path=artifact_path(manifest);original=path.read_bytes()
    try:
        path.unlink()
        with pytest.raises(IntegrityFailure): get_result(db,req['request_id'],who)
    finally: path.write_bytes(original)


def test_http_analysis_status_uses_durable_request_identity(api_env):
    e=api_env;c=e['client'];c.headers['Authorization']='Bearer '+e['token'](roles=['administrator'])
    body=analysis(e);body.pop('endpoint')
    r=c.post('/v1/analysis-runs',json=body,headers={'Idempotency-Key':'http-analysis'})
    assert r.status_code==202
    read=c.get(r.headers['Location'])
    assert read.status_code==200 and read.json()['status']=='queued'
    assert read.json()['resolved']['rule_versions'][0]['config']['minimum_lines']==100
    assert c.post(r.headers['Location']+'/cancel').json()['status']=='cancelled'


def test_cancel_after_failed_dispatch_finishes_durable_request(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'cancel-no-run',analysis(e))
    class NoRun:
        def ensure_run(self,key,resolved): raise ConnectionError('No run was created')
        def cancel_run(self,key,resolved): return True
    launcher=NoRun()
    assert dispatch_once(db,launcher)['status']=='retryable'
    cancel_request(db,who,req['request_id'])
    assert dispatch_once(db,launcher)['status']=='cancelled'
    assert get_request(db,who,req['request_id'])['status']=='cancelled'


def test_lost_ack_cancellation_keeps_reconciling_until_external_ack(api_env):
    e=api_env;db=e['db'];who=actor(e,['administrator']);req=accept_request(db,who,'cancel-lost-ack',analysis(e))
    class ExternalRun:
        acknowledged=False
        def ensure_run(self,key,resolved): raise ConnectionError('External run exists but ACK was lost')
        def cancel_run(self,key,resolved): return self.acknowledged
    launcher=ExternalRun()
    assert dispatch_once(db,launcher)['status']=='retryable'
    cancel_request(db,who,req['request_id'])
    assert dispatch_once(db,launcher)['status']=='cancelling'
    assert get_request(db,who,req['request_id'])['status']=='dispatched'
    assert db.execute('SELECT status FROM request_outbox WHERE request_id=%s',(req['request_id'],)).fetchone()[0]=='pending'
    launcher.acknowledged=True
    assert dispatch_once(db,launcher)['status']=='cancelled'
    assert get_request(db,who,req['request_id'])['status']=='cancelled'


def test_dagster_cancellation_reconciles_persistent_run_state():
    from dagster import DagsterRunStatus
    from fiscal_sentry.contracts.identity import canonical_id
    from uuid import uuid5,NAMESPACE_URL
    @op
    def tiny(): return 1
    @job(executor_def=in_process_executor)
    def tiny_job(): tiny()
    resolved={'version':1}
    with DagsterInstance.ephemeral() as instance:
        launcher=DagsterLauncher(instance,tiny_job,lambda inputs:{},lambda run:None)
        assert launcher.cancel_run('a'*64,resolved) is True  # no external run
        identity=launcher.ensure_run('a'*64,resolved)
        assert launcher.cancel_run('a'*64,resolved) is True  # not started
        assert instance.get_run_by_id(identity).status==DagsterRunStatus.CANCELED
        assert launcher.cancel_run('a'*64,resolved) is True  # repeated acknowledgment
        with pytest.raises(IntegrityFailure): launcher.cancel_run('a'*64,{'version':2})
        key='b'*64;running=str(uuid5(NAMESPACE_URL,'fiscal-sentry:'+key))
        instance.create_run_for_job(tiny_job,run_id=running,status=DagsterRunStatus.STARTED,
            tags={'dagster/run_key':key,'fiscal_sentry/input_hash':canonical_id('dispatch_inputs',resolved)})
        pending=DagsterLauncher(instance,tiny_job,lambda inputs:{},lambda run:None,cancel=lambda run:None)
        assert pending.cancel_run(key,resolved) is False
        acknowledged=DagsterLauncher(instance,tiny_job,lambda inputs:{},lambda run:None,
            cancel=lambda run:instance.report_run_canceled(run))
        assert acknowledged.cancel_run(key,resolved) is True
        assert instance.get_run_by_id(running).status==DagsterRunStatus.CANCELED


def test_dagster_creation_ack_loss_reuses_created_run(monkeypatch):
    @op
    def tiny(): return 1
    @job(executor_def=in_process_executor)
    def tiny_job(): tiny()
    with DagsterInstance.ephemeral() as instance:
        original=instance.create_run_for_job
        def lost_ack(*args,**kwargs):
            original(*args,**kwargs)
            raise ConnectionError('Synthetic lost creation response')
        monkeypatch.setattr(instance,'create_run_for_job',lost_ack)
        launcher=DagsterLauncher(instance,tiny_job,lambda inputs:{},lambda run:None)
        identity=launcher.ensure_run('a'*64,{'version':1})
        assert instance.get_run_by_id(identity) is not None
        assert len(instance.get_runs())==1
