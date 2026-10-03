"""Real catalog recovery, fenced attempts and reference-aware staging cleanup."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib
from pathlib import Path
from uuid import uuid4
from psycopg.types.json import Jsonb
import pytest
from fiscal_sentry.jobs.requests import accept_request
from fiscal_sentry.jobs.reconcile import claim_recovery_attempt,reconcile_run
from fiscal_sentry.storage.retention import garbage_collection_candidates,delete_staging_candidate
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.contracts.errors import IntegrityFailure,StaleVersion,IdempotencyConflict
from fiscal_sentry.catalog.publication import publish_snapshot


def setup(e,key='recovery'):
    pub=e['publication'];rule=pub['context']['batch_context']['rule']
    who={'sub':'fictional-analyst','roles':['administrator'],'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    body={'endpoint':'analysis','revision_ids':e['scope']['revision_ids'],'reference_ids':[],
      'rules':[{'rule_id':'R001','rule_hash':rule['rule_hash'],'config_hash':rule['config_hash']}],'cohort':e['scope']['cohort']}
    request=accept_request(e['db'],who,key,body)
    attempt=claim_recovery_attempt(e['db'],request['request_id'])
    state={k:attempt[k] for k in ('execution_id','run_key','input_hash','owner_token','attempt')}
    state['status']='started'
    return request['request_id'],attempt,state


def inventory(db,root,age=8):
    root.mkdir(exist_ok=True);path=root/'incomplete.pending';path.write_bytes(b'private incomplete scratch')
    digest=hashlib.sha256(path.read_bytes()).hexdigest();object_id=canonical_id('staging_object',{'uri':path.as_uri(),'hash':digest})
    run=str(uuid4())
    db.execute("INSERT INTO pipeline_run(run_id,fingerprint,attempt,resolved_inputs,stage,status) VALUES (%s,%s,1,'{}','failed','failed')",(run,canonical_id('fixture_run',{'run':run})))
    db.execute('INSERT INTO staging_object(object_id,run_id,uri,content_hash,bytes,created_at) VALUES (%s,%s,%s,%s,%s,%s)',(object_id,run,path.as_uri(),digest,path.stat().st_size,datetime.now(timezone.utc)-timedelta(days=age)))
    return {'contract_version':1,'staging_root':str(root),'grace_days':7,'items':[{'object_id':object_id,'uri':path.as_uri(),'sha256':digest,'bytes':path.stat().st_size}]}


def test_lost_ack_and_referenced_artifact_retention(api_env,tmp_path):
    e=api_env;db=e['db'];identity,attempt,state=setup(e)
    assert reconcile_run(db,identity,state,{'completion':e['publication']})['action']=='attach_existing'
    assert db.execute('SELECT execution_id FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()[0]==attempt['execution_id']
    inv=inventory(db,tmp_path/'staging')
    assert inv['items'][0]['object_id'] in garbage_collection_candidates(db,inv)
    bundle=e['publication']['bundles'][0]
    inv['items'].append({'object_id':bundle['bundle_id'],'uri':bundle['manifest_artifact']['uri'],'sha256':bundle['manifest_artifact']['sha256'],'bytes':bundle['manifest_artifact']['bytes']})
    assert bundle['bundle_id'] not in garbage_collection_candidates(db,inv)


def test_repeated_execution(api_env):
    e=api_env;db=e['db'];identity,attempt,state=setup(e)
    first=reconcile_run(db,identity,state,{})
    assert first==reconcile_run(db,identity,state,{})
    assert first['action']=='attach_existing'
    result=reconcile_run(db,identity,state|{'status':'success'},{'completion':e['publication']})
    assert result['action']=='resume_publication' and result['snapshot_id']==e['publication']['snapshot_id']
    assert reconcile_run(db,identity,state|{'status':'success'},{'completion':e['publication']})['action']=='already_published'
    assert db.execute('SELECT count(*) FROM snapshot WHERE snapshot_id=%s',(result['snapshot_id'],)).fetchone()[0]==1


def test_changed_input_version(api_env):
    e=api_env;identity,attempt,state=setup(e)
    with pytest.raises(IntegrityFailure):reconcile_run(e['db'],identity,state|{'input_hash':'9'*64},{})
    with pytest.raises(StaleVersion):reconcile_run(e['db'],identity,state|{'owner_token':str(uuid4())},{})
    changed=deepcopy(e['publication']);changed['context']['count_input']['ledger']['scope']['cohort']='different'
    with pytest.raises(IntegrityFailure):reconcile_run(e['db'],identity,state|{'status':'success'},{'completion':changed})
    assert e['db'].execute('SELECT status FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()[0]=='running'


def test_partial_failure_is_visible(api_env):
    e=api_env;identity,attempt,state=setup(e)
    result=reconcile_run(e['db'],identity,state|{'status':'success'},{})
    assert result['action']=='failed' and result['error_code']=='incomplete_build'
    assert e['db'].execute('SELECT status,error_code FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()==('failed','incomplete_build')


def test_expired_lease_retries_new_attempt_and_fences_stale_owner(api_env):
    e=api_env;db=e['db'];identity,attempt,state=setup(e)
    db.execute("UPDATE recovery_attempt SET lease_until=now()-interval '1 second' WHERE request_id=%s",(identity,))
    assert reconcile_run(db,identity,state,{})['action']=='wait_lease'
    assert reconcile_run(db,identity,state|{'status':'missing'},{})['action']=='retry'
    newer=claim_recovery_attempt(db,identity)
    assert newer['attempt']==2 and newer['run_key']!=attempt['run_key']
    with pytest.raises(StaleVersion):reconcile_run(db,identity,state|{'status':'success'},{'completion':e['publication']})
    assert claim_recovery_attempt(db,identity)==newer


def test_cancellation_before_and_after_commit(api_env):
    e=api_env;db=e['db'];identity,attempt,state=setup(e)
    db.execute('UPDATE analysis_request SET cancel_requested=true WHERE request_id=%s',(identity,))
    assert reconcile_run(db,identity,state|{'status':'success'},{'completion':e['publication']})['action']=='cancelled'
    another,_,state2=setup(e,'committed')
    reconcile_run(db,another,state2|{'status':'success'},{'completion':e['publication']})
    # Terminal request cannot be rewritten even if executor now reports cancellation.
    assert reconcile_run(db,another,state2|{'status':'canceled'},{})['action']=='already_published'


def test_complete_orphan_publication_keeps_prior_pointer(api_env,tmp_path):
    from publication_fixture import build_publication
    e=api_env;db=e['db'];pub=e['publication']
    private=build_publication({'context':pub['context']},tmp_path,minimum_lines=200)
    publish_snapshot(db,pub,'pilot',0)
    from fiscal_sentry.cases.service import create_case,get_case
    case_actor={'sub':'fictional-analyst','roles':['analyst'],'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    case=create_case(db,case_actor,'historical-case',{'signal_ids':[pub['bundles'][0]['signal_id']],'title':'Fictional historical evidence'})
    pinned=deepcopy(case)

    # Request pins the new rule so private completion cannot substitute another configuration.
    rule=private['context']['batch_context']['rule']
    who={'sub':'fictional','roles':['administrator'],'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    # Register new rule via a ready reference snapshot first, then build a distinct completion.
    # The accepted request contract resolves only cataloged rule versions.
    publish_snapshot(db,private,None,None)
    identity=accept_request(db,who,'orphan',{'endpoint':'analysis','revision_ids':e['scope']['revision_ids'],'reference_ids':[],
      'cohort':e['scope']['cohort'],'rules':[{'rule_id':'R001','rule_hash':rule['rule_hash'],'config_hash':rule['config_hash']}]})['request_id']
    attempt=claim_recovery_attempt(db,identity);state={k:attempt[k] for k in ('execution_id','run_key','input_hash','owner_token','attempt')}|{'status':'success'}
    # A new closed private analysis object has not yet been registered ready.
    import duckdb,shutil
    from fiscal_sentry.features.monthly import artifact_path
    from fiscal_sentry.storage.artifacts import commit_artifact
    from fiscal_sentry.catalog.publication import prepare_snapshot
    path=tmp_path/'orphan.duckdb';shutil.copyfile(artifact_path(private['analysis_artifact']),path)
    path.chmod(0o600)
    with duckdb.connect(str(path)) as writer:writer.execute('CREATE TABLE private_build_marker(value VARCHAR)')
    artifact=commit_artifact(path,Path(private['context']['artifact_root']),hashlib.sha256(path.read_bytes()).hexdigest())
    private=prepare_snapshot(artifact,private['context'],private['bundles'],str(uuid4()))
    assert db.execute('SELECT 1 FROM snapshot WHERE snapshot_id=%s',(private['snapshot_id'],)).fetchone() is None
    result=reconcile_run(db,identity,state,{'completion':private})
    assert result['snapshot_id']==private['snapshot_id']
    assert get_case(db,case['case_id'],case_actor)==pinned
    assert db.execute("SELECT snapshot_id FROM snapshot_channel WHERE channel_name='pilot'").fetchone()[0]==pub['snapshot_id']


def test_staging_grace_holds_and_recheck_before_delete(api_env,tmp_path):
    db=api_env['db'];inv=inventory(db,tmp_path/'staging');item=inv['items'][0]
    assert garbage_collection_candidates(db,inv)==[item['object_id']]
    db.execute('INSERT INTO retention_hold(content_hash,reason) VALUES (%s,%s)',(item['sha256'],'fictional administrative hold'))
    assert not delete_staging_candidate(db,item['object_id'],inv)
    assert Path(item['uri'].removeprefix('file://')).exists()
    db.execute('DELETE FROM retention_hold WHERE content_hash=%s',(item['sha256'],))
    assert delete_staging_candidate(db,item['object_id'],inv)
    assert not Path(item['uri'].removeprefix('file://')).exists()
    assert not delete_staging_candidate(db,item['object_id'],inv)
    fresh=inventory(db,tmp_path/'fresh',age=1)
    assert garbage_collection_candidates(db,fresh)==[]


def test_heartbeat_and_real_dagster_observation(api_env):
    from fiscal_sentry.jobs.reconcile import renew_recovery_lease,observe_executor
    from fiscal_sentry.jobs.dispatcher import DagsterLauncher
    from dagster import DagsterInstance,op,job
    @op
    def nothing():return 1
    @job
    def recovery_job():nothing()
    e=api_env;db=e['db'];identity,attempt,state=setup(e)
    resolved=db.execute('SELECT resolved FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()[0]
    with DagsterInstance.ephemeral() as instance:
        assert observe_executor(instance,attempt)['status']=='missing'
        launcher=DagsterLauncher(instance,recovery_job,lambda _: {},lambda _:None)
        assert launcher.ensure_run(attempt['run_key'],resolved)==attempt['execution_id']
        assert observe_executor(instance,attempt)['status']=='not_started'
    db.execute("UPDATE recovery_attempt SET lease_until=now()-interval '1 second' WHERE request_id=%s",(identity,))
    assert renew_recovery_lease(db,identity,attempt['owner_token'])
    with pytest.raises(StaleVersion):renew_recovery_lease(db,identity,str(uuid4()))
    assert reconcile_run(db,identity,state,{})['action']=='attach_existing'


def test_staging_references_and_changed_files_are_retained(api_env,tmp_path):
    db=api_env['db'];inv=inventory(db,tmp_path/'staging');item=inv['items'][0]
    # A nested historical observation is a retention reference even without a
    # complete artifact row. It is rechecked immediately before deletion.
    revision=api_env['scope']['revision_ids'][0]
    db.execute('INSERT INTO revision_observation(revision_id,release_label,observed_at,metadata) VALUES (%s,%s,now(),%s)',(revision,'fictional-hold',Jsonb({'retained':{'uri':item['uri']}})))
    assert garbage_collection_candidates(db,inv)==[]
    assert not delete_staging_candidate(db,item['object_id'],inv)
    other=inventory(db,tmp_path/'changed');path=Path(other['items'][0]['uri'].removeprefix('file://'));path.write_bytes(b'changed')
    assert garbage_collection_candidates(db,other)==[]
    assert not delete_staging_candidate(db,other['items'][0]['object_id'],other)
    outside=deepcopy(inv);outside['staging_root']=str(tmp_path/'changed')
    assert garbage_collection_candidates(db,outside)==[]


def test_cancellation_waits_for_executor_and_failure_is_terminal(api_env):
    e=api_env;db=e['db'];identity,attempt,state=setup(e)
    db.execute('UPDATE analysis_request SET cancel_requested=true WHERE request_id=%s',(identity,))
    assert reconcile_run(db,identity,state,{})['action']=='cancel_executor'
    assert reconcile_run(db,identity,state|{'status':'canceled'},{})['action']=='cancelled'
    other,_,state=setup(e,'failed-executor')
    assert reconcile_run(db,other,state|{'status':'failure'},{})['action']=='failed'
    assert reconcile_run(db,other,state,{})['action']=='failed'
    with pytest.raises(IdempotencyConflict):claim_recovery_attempt(db,other)


def test_corrupt_completion_does_not_change_request_or_active_snapshot(api_env):
    from fiscal_sentry.features.monthly import artifact_path
    e=api_env;db=e['db'];identity,attempt,state=setup(e)
    path=artifact_path(e['publication']['analysis_artifact']);original=path.read_bytes();path.chmod(0o644)
    try:
        path.write_bytes(b'inaccessible evidence')
        with pytest.raises(IntegrityFailure):reconcile_run(db,identity,state|{'status':'success'},{'completion':e['publication']})
        assert db.execute('SELECT status FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()[0]=='running'
    finally:path.write_bytes(original)


def test_recovery_generation_fences_old_dispatch_and_cancels_current_executor(api_env):
    from dagster import DagsterInstance,op,job
    from fiscal_sentry.jobs.dispatcher import dispatch_once,DagsterLauncher
    from fiscal_sentry.jobs.requests import cancel_request
    from fiscal_sentry.jobs.reconcile import observe_executor
    @op
    def nothing():return 1
    @job
    def recovery_job():nothing()
    e=api_env;db=e['db'];identity,first,state=setup(e)
    db.execute("UPDATE recovery_attempt SET lease_until=now()-interval '1 second' WHERE request_id=%s",(identity,))
    reconcile_run(db,identity,state|{'status':'missing'},{})
    current=claim_recovery_attempt(db,identity)
    resolved=db.execute('SELECT resolved FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()[0]
    who={'sub':'fictional-analyst','roles':['administrator'],'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    with DagsterInstance.ephemeral() as instance:
        launcher=DagsterLauncher(instance,recovery_job,lambda _: {},lambda _:None)
        launcher.ensure_run(current['run_key'],resolved)
        assert dispatch_once(db,launcher)['status']=='idle'
        assert instance.get_run_by_id(first['execution_id']) is None
        cancel_request(db,who,identity)
        assert dispatch_once(db,launcher)['status']=='cancelled'
        assert observe_executor(instance,current)['status']=='canceled'
        assert instance.get_run_by_id(first['execution_id']) is None


def test_recovery_takeover_is_blocked_while_dispatch_rpc_is_in_flight(api_env):
    from threading import Thread,Event
    import psycopg
    from psycopg import sql
    from fiscal_sentry.jobs.dispatcher import dispatch_once
    e=api_env;db=e['db'];identity,_,_=setup(e)
    db.execute("UPDATE request_outbox SET status='pending' WHERE request_id=%s",(identity,))
    started=Event();release=Event();result=[]
    schema=db.execute('SELECT current_schema()').fetchone()[0]
    class SlowLauncher:
        def ensure_run(self,key,resolved):
            started.set();assert release.wait(10)
            from uuid import uuid5,NAMESPACE_URL
            return str(uuid5(NAMESPACE_URL,'fiscal-sentry:'+key))
    def dispatch():
        with psycopg.connect(db.info.dsn,autocommit=True) as other:
            other.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
            result.append(dispatch_once(other,SlowLauncher()))
    thread=Thread(target=dispatch);thread.start();assert started.wait(10)
    try:
        db.execute("UPDATE request_outbox SET lease_until=now()-interval '1 second' WHERE request_id=%s",(identity,))
        with pytest.raises(IdempotencyConflict):claim_recovery_attempt(db,identity)
    finally:release.set();thread.join(10)
    assert result[0]['status']=='dispatched'
