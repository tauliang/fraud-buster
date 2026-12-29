"""Private shared analysis: trusted mappings, actual execution and fenced publication."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import platform
import os
import shutil
import subprocess
import time

from psycopg.rows import dict_row
import pytest

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json, input_fingerprint
from fraud_buster.jobs.requests import accept_request


def accepted(e, key='shared-analysis'):
    rule=e['publication']['context']['batch_context']['rule']
    who={'sub':'fictional-shared-operator','roles':['administrator'],
         'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    body={'endpoint':'analysis','revision_ids':e['scope']['revision_ids'],'reference_ids':[],
          'rules':[{k:rule[k] for k in ('rule_id','rule_hash','config_hash')}],
          'cohort':e['scope']['cohort']}
    response=accept_request(e['db'],who,key,body)
    with e['db'].cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT * FROM analysis_request WHERE request_id=%s',(response['request_id'],))
        return cursor.fetchone()


def test_missing_operator_mapping_blocks_accepted_request(api_env):
    from fraud_buster.operations.shared_analysis import work_once
    row=accepted(api_env)
    result=work_once(api_env['db'],api_env['settings'],{'contract_version':1,'entries':[]})
    assert result['status']=='blocked'
    assert result['error_code']=='operator_mapping_required'
    assert api_env['db'].execute('SELECT status,error_code FROM analysis_request WHERE request_id=%s',
        (row['request_id'],)).fetchone()==('blocked','operator_mapping_required')
    assert api_env['db'].execute('SELECT count(*) FROM recovery_attempt WHERE request_id=%s',
        (row['request_id'],)).fetchone()[0]==0


def reviewed(e, row, tmp_path):
    from fraud_buster.operations.shared_analysis import mapping_key
    context=deepcopy(e['publication']['context'])
    run=context['batch_context']['feature_context']
    build=tmp_path/'shared-build';build.mkdir()
    run['build_root']=str(build)
    run['dependency_lock_hash']=hashlib.sha256(Path('uv.lock').read_bytes()).hexdigest()
    run['runtime_version']=platform.python_version()
    run['config_hashes']=[canonical_id('shared_fixture',{'version':'1'})]
    run['fingerprint']=input_fingerprint({k:run[k] for k in ('revision_ids','reference_ids','transform_commit',
        'policy_hashes','config_hashes','dependency_lock_hash','runtime_version','input_ids')})
    run['snapshot_id']=run['fingerprint']
    entry={'input_key':mapping_key(row['resolved']),
           'approval':{'reviewer':'fictional-operator','evidence_hash':'e'*64},
           'inputs':context['count_input'],'context':run,'sources':context['sources'],
           'rule':context['batch_context']['rule']}
    settings=e['settings']|{'build_root':build,'analytics_threads':4,
        'analytics_memory_limit_bytes':1024**3,'spill_limit_bytes':1024**3}
    return entry,settings


def test_operator_manifest_requires_exact_digest_and_entries(tmp_path):
    from fraud_buster.operations.shared_analysis import load_operator_manifest
    p=tmp_path/'operator.json';p.write_bytes(canonical_json({'contract_version':1,'entries':[]}))
    digest=hashlib.sha256(p.read_bytes()).hexdigest()
    assert load_operator_manifest(p,digest)['entries']==[]
    with pytest.raises(IntegrityFailure):load_operator_manifest(p,'0'*64)
    alias=tmp_path/'alias';alias.symlink_to(p)
    with pytest.raises(ValueError):load_operator_manifest(alias,digest)
    p.write_text('{"contract_version":1,"entries":[],"client_code":"unsafe"}')
    with pytest.raises(ValueError):load_operator_manifest(p,hashlib.sha256(p.read_bytes()).hexdigest())


def test_reviewed_inputs_cannot_change_accepted_scope_sources_or_rules(api_env,tmp_path):
    from fraud_buster.jobs.reconcile import claim_recovery_attempt
    from fraud_buster.operations.shared_analysis import prepare_request,load_operator_manifest
    row=accepted(api_env);entry,settings=reviewed(api_env,row,tmp_path)
    attempt=claim_recovery_attempt(api_env['db'],str(row['request_id']))
    prepared=prepare_request(row['resolved'],entry,attempt,settings)
    assert prepared['context']['run_id']==attempt['execution_id']
    assert prepared['context']['owner_token']==attempt['owner_token']
    p=tmp_path/'reviewed.json';p.write_bytes(canonical_json({'contract_version':1,'entries':[entry]}))
    assert load_operator_manifest(p,hashlib.sha256(p.read_bytes()).hexdigest())['entries'][0]['input_key']==entry['input_key']
    for entries in ([entry,entry],[entry|{'approval':{'reviewer':'','evidence_hash':'e'*64}}],[entry|{'code':'forbidden'}]):
        p.write_bytes(canonical_json({'contract_version':1,'entries':entries}))
        with pytest.raises(ValueError):load_operator_manifest(p,hashlib.sha256(p.read_bytes()).hexdigest())
    for altered in ('scope','source','rule','runtime','budget','foundation','inventory','root'):
        bad=deepcopy(entry)
        if altered=='scope':bad['inputs']['ledger']['scope']['cohort']='foreign'
        elif altered=='source':bad['sources'][0]['artifact']['sha256']='0'*64
        elif altered=='rule':bad['rule']['config_hash']='0'*64
        elif altered=='runtime':bad['context']['dependency_lock_hash']='0'*64
        elif altered=='budget':bad['context']['resource_limits']['memory_mb']=4096
        elif altered=='foundation':bad['inputs']['foundation_checks']={'source':'failed'}
        elif altered=='inventory':bad['sources']=[]
        else:bad['sources'][0]['artifact']['root']=str(tmp_path)
        from fraud_buster.contracts.errors import CapabilityBlocked
        with pytest.raises((IntegrityFailure,ValueError,CapabilityBlocked)):
            prepare_request(row['resolved'],bad,attempt,settings)
    wrong=deepcopy(attempt);wrong['input_hash']='0'*64
    with pytest.raises(IntegrityFailure):prepare_request(row['resolved'],entry,wrong,settings)
    wrong=deepcopy(entry);wrong['input_key']='0'*64
    with pytest.raises(IntegrityFailure):prepare_request(row['resolved'],wrong,attempt,settings)


def test_producer_closes_real_evidence_and_reuses_only_verified_receipt(api_env,tmp_path):
    from fraud_buster.jobs.reconcile import claim_recovery_attempt
    from fraud_buster.operations.shared_analysis import prepare_request,produce_completion,completion_path,shared_analysis_job
    from fraud_buster.evidence.verify import recompute
    row=accepted(api_env);entry,settings=reviewed(api_env,row,tmp_path)
    attempt=claim_recovery_attempt(api_env['db'],str(row['request_id']))
    prepared=prepare_request(row['resolved'],entry,attempt,settings)
    publication=produce_completion(prepared)
    assert publication['bundles'] and recompute(publication['bundles'][0])['rows']>0
    assert api_env['db'].execute('SELECT count(*) FROM snapshot WHERE snapshot_id=%s',
        (publication['snapshot_id'],)).fetchone()[0]==0
    assert produce_completion(prepared)==publication
    descriptor=tmp_path/'descriptor.json';descriptor.write_bytes(canonical_json(prepared))
    config={'ops':{'shared_analysis_op':{'config':{'descriptor':str(descriptor),
            'sha256':hashlib.sha256(descriptor.read_bytes()).hexdigest()}}}}
    assert shared_analysis_job.execute_in_process(run_config=config).success
    receipt=json.loads(completion_path(prepared).read_text())
    foreign=deepcopy(receipt);foreign['completion']=api_env['publication']
    completion_path(prepared).write_bytes(canonical_json(foreign))
    with pytest.raises(IntegrityFailure):produce_completion(prepared)
    receipt['completion']['manifest_hash']='0'*64
    completion_path(prepared).write_bytes(canonical_json(receipt))
    with pytest.raises(IntegrityFailure):produce_completion(prepared)
    completion_path(prepared).write_text('{}')
    with pytest.raises(IntegrityFailure):produce_completion(prepared)


def test_actual_workspace_submission_publishes_once_and_preserves_channel(api_env,tmp_path):
    from dagster import DagsterInstance
    from dagster._core.workspace.context import WorkspaceProcessContext
    from dagster._core.workspace.load_target import ModuleTarget
    from dagster._daemon.run_coordinator.queued_run_coordinator_daemon import QueuedRunCoordinatorDaemon
    from fraud_buster.operations.shared_analysis import work_once
    row=accepted(api_env);entry,settings=reviewed(api_env,row,tmp_path)
    before=api_env['db'].execute("SELECT snapshot_id FROM snapshot_channel WHERE channel_name='pilot'").fetchone()
    home=tmp_path/'dagster';home.mkdir()
    target=ModuleTarget('fraud_buster.operations.shared_analysis','defs',str(Path.cwd()),'shared-analysis')
    with DagsterInstance.local_temp(str(home)) as instance:
        with WorkspaceProcessContext(instance,target) as workspace:
            daemon=QueuedRunCoordinatorDaemon(interval_seconds=1)
            deadline=time.monotonic()+45
            while time.monotonic()<deadline:
                result=work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},
                                 instance=instance,workspace=workspace)
                if result['status']=='complete':break
                assert result['status'] not in ('failed','blocked'),result
                list(daemon.run_iteration(workspace))
                time.sleep(.1)
            else:pytest.fail('Actual shared Dagster execution did not publish')
            assert work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},
                             instance=instance,workspace=workspace)['status']=='idle'
            assert len(instance.get_runs())==1
    assert api_env['db'].execute('SELECT status FROM analysis_request WHERE request_id=%s',
        (row['request_id'],)).fetchone()[0]=='complete'
    assert api_env['db'].execute("SELECT snapshot_id FROM snapshot_channel WHERE channel_name='pilot'").fetchone()==before


def test_lost_submission_ack_reuses_queued_run_and_cancellation_prevents_publication(api_env,tmp_path,monkeypatch):
    from dagster import DagsterInstance, DagsterRunStatus
    from dagster._core.workspace.context import WorkspaceProcessContext
    from dagster._core.workspace.load_target import ModuleTarget
    from fraud_buster.jobs.requests import cancel_request
    from fraud_buster.operations.shared_analysis import work_once
    row=accepted(api_env);entry,settings=reviewed(api_env,row,tmp_path)
    target=ModuleTarget('fraud_buster.operations.shared_analysis','defs',str(Path.cwd()),'shared-analysis')
    home=tmp_path/'dagster';home.mkdir()
    with DagsterInstance.local_temp(str(home)) as instance:
        with WorkspaceProcessContext(instance,target) as workspace:
            original=instance.submit_run
            def lost_ack(*args,**kwargs):
                original(*args,**kwargs)
                raise OSError('simulated lost acknowledgement after real queue commit')
            monkeypatch.setattr(instance,'submit_run',lost_ack)
            first=work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},instance=instance,workspace=workspace)
            assert first['status']=='retryable'
            monkeypatch.setattr(instance,'submit_run',original)
            work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},instance=instance,workspace=workspace)
            assert len(instance.get_runs())==1
            actor={'sub':row['principal_id'],'roles':['administrator'],
                   'data_scopes':[{k:api_env['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
            cancel_request(api_env['db'],actor,str(row['request_id']))
            result=work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},instance=instance,workspace=workspace)
            assert result['status']=='cancelled'
            assert instance.get_runs()[0].status==DagsterRunStatus.CANCELED
    assert api_env['db'].execute('SELECT snapshot_id FROM recovery_attempt WHERE request_id=%s',(row['request_id'],)).fetchone()==(None,)


def test_removed_mapping_stops_existing_queued_executor_before_blocking(api_env,tmp_path):
    from dagster import DagsterInstance, DagsterRunStatus
    from dagster._core.workspace.context import WorkspaceProcessContext
    from dagster._core.workspace.load_target import ModuleTarget
    from fraud_buster.operations.shared_analysis import work_once
    row=accepted(api_env);entry,settings=reviewed(api_env,row,tmp_path)
    target=ModuleTarget('fraud_buster.operations.shared_analysis','defs',str(Path.cwd()),'shared-analysis')
    home=tmp_path/'dagster';home.mkdir()
    with DagsterInstance.local_temp(str(home)) as instance:
        with WorkspaceProcessContext(instance,target) as workspace:
            work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},instance=instance,workspace=workspace)
            result=work_once(api_env['db'],settings,{'contract_version':1,'entries':[]},instance=instance,workspace=workspace)
            assert result['status']=='blocked'
            assert instance.get_runs()[0].status==DagsterRunStatus.CANCELED


def test_changed_descriptor_stops_queued_executor_and_records_conflict(api_env,tmp_path):
    from dagster import DagsterInstance,DagsterRunStatus
    from dagster._core.workspace.context import WorkspaceProcessContext
    from dagster._core.workspace.load_target import ModuleTarget
    from fraud_buster.operations.shared_analysis import work_once
    row=accepted(api_env);entry,settings=reviewed(api_env,row,tmp_path)
    target=ModuleTarget('fraud_buster.operations.shared_analysis','defs',str(Path.cwd()),'shared-analysis')
    home=tmp_path/'dagster';home.mkdir()
    with DagsterInstance.local_temp(str(home)) as instance:
        with WorkspaceProcessContext(instance,target) as workspace:
            work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},instance=instance,workspace=workspace)
            descriptor=Path(instance.get_runs()[0].run_config['ops']['shared_analysis_op']['config']['descriptor'])
            descriptor.write_text('{}')
            result=work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},instance=instance,workspace=workspace)
            assert result['status']=='blocked' and result['error_code']=='operator_input_conflict'
            assert instance.get_runs()[0].status==DagsterRunStatus.CANCELED


def test_terminal_cancellation_cannot_be_overwritten_by_input_block(api_env):
    from fraud_buster.jobs.requests import cancel_request
    from fraud_buster.operations.shared_analysis import _finish
    row=accepted(api_env)
    actor={'sub':row['principal_id'],'roles':['administrator'],
           'data_scopes':[{k:api_env['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    cancel_request(api_env['db'],actor,str(row['request_id']))
    assert _finish(api_env['db'],row['request_id'],'blocked','operator_mapping_required')['status']=='cancelled'


def test_expired_missing_executor_is_reconciled_before_another_writer(api_env,tmp_path):
    from dagster import DagsterInstance
    from fraud_buster.jobs.reconcile import claim_recovery_attempt
    from fraud_buster.operations.shared_analysis import work_once
    row=accepted(api_env);entry,settings=reviewed(api_env,row,tmp_path)
    claim_recovery_attempt(api_env['db'],str(row['request_id']))
    api_env['db'].execute("UPDATE recovery_attempt SET lease_until=now()-interval '1 second' WHERE request_id=%s",(row['request_id'],))
    with DagsterInstance.ephemeral() as instance:
        result=work_once(api_env['db'],settings,{'contract_version':1,'entries':[entry]},instance=instance,workspace=object())
    assert result['status']=='retry'
    assert api_env['db'].execute('SELECT state FROM recovery_attempt WHERE request_id=%s',(row['request_id'],)).fetchone()[0]=='abandoned'


def test_unknown_executor_cannot_be_declared_stopped_when_mapping_is_missing(api_env):
    from fraud_buster.jobs.reconcile import claim_recovery_attempt
    from fraud_buster.operations.shared_analysis import work_once
    row=accepted(api_env);claim_recovery_attempt(api_env['db'],str(row['request_id']))
    assert work_once(api_env['db'],api_env['settings'],{'contract_version':1,'entries':[]})['status']=='blocked_pending_executor'
    assert api_env['db'].execute('SELECT status FROM analysis_request WHERE request_id=%s',(row['request_id'],)).fetchone()[0]=='running'


def test_service_loop_records_block_then_stops_without_losing_catalog(api_env):
    from contextlib import contextmanager
    from threading import Event,Timer
    from fraud_buster.operations.shared_analysis import serve
    row=accepted(api_env)
    @contextmanager
    def connection():yield api_env['db']
    stop=Event();timer=Timer(.05,stop.set);timer.start()
    try:serve(api_env['settings'],{'contract_version':1,'entries':[]},None,None,stop,connection)
    finally:timer.cancel()
    assert api_env['db'].execute('SELECT status FROM analysis_request WHERE request_id=%s',(row['request_id'],)).fetchone()[0]=='blocked'


def test_optional_compose_retains_shared_boundary_and_requires_reviewed_file(tmp_path):
    from fraud_buster.operations.host_paths import validate_host_roots
    deployment=tmp_path/'deploy';deployment.mkdir()
    for name in ('compose.yaml','compose.analysis.yaml'):
        shutil.copyfile(Path('deploy')/name,deployment/name)
    (deployment/'shared.env').write_text('FRAUD_BUSTER_AUTH_MODE=oidc\n')
    env=os.environ.copy()
    for key,name in [('HHS_DATA_ROOT','raw'),('FRAUD_BUSTER_BUILD_HOST','build'),
                     ('FRAUD_BUSTER_ARTIFACT_HOST','artifacts'),('FRAUD_BUSTER_DAGSTER_HOST','dagster'),
                     ('FRAUD_BUSTER_SECRET_ROOT','secrets')]:
        root=tmp_path/name;root.mkdir();env[key]=str(root)
    for name in ('postgres_password','database_url','cursor_secret','tls_certificate','tls_key'):
        (tmp_path/'secrets'/name).write_text('fictional-test-placeholder')
    manifest=tmp_path/'reviewed.json';manifest.write_text('{"contract_version":1,"entries":[]}')
    env.update(FRAUD_BUSTER_PUBLIC_HOST='fictional.example.test',
               FRAUD_BUSTER_ANALYSIS_MANIFEST_HOST=str(manifest),
               FRAUD_BUSTER_ANALYSIS_MANIFEST_SHA256=hashlib.sha256(manifest.read_bytes()).hexdigest(),
               FRAUD_BUSTER_HOST_ROOTS_JSON=json.dumps(validate_host_roots(env)))
    command=['docker','compose','-f',str(deployment/'compose.yaml'),'-f',str(deployment/'compose.analysis.yaml'),
             '--profile','shared-analysis','config','--format','json']
    result=subprocess.run(command,env=env,capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    services=json.loads(result.stdout)['services'];worker=services['analysis-worker']
    assert not worker.get('ports') and set(worker['networks'])=={'private'}
    assert worker['environment']['FRAUD_BUSTER_AUTH_MODE']=='oidc'
    assert worker['command']==['python','-m','fraud_buster.operations.shared_analysis']
    mount=next(v for v in worker['volumes'] if v['target']=='/srv/fraud_buster/reviewed-analysis.json')
    assert mount['read_only'] and mount['bind'].get('create_host_path',False) is False
    assert 'fraud_buster.operations.shared_analysis' in services['user-code']['command']
    previous = env | dict(COMPOSE_PROJECT_NAME='prior-shared', FRAUD_BUSTER_CONTAINER_ROOT='/srv/prior',
                          FRAUD_BUSTER_POSTGRES_NAME='prior_catalog')
    config = json.loads(subprocess.check_output(command, env=previous, text=True))
    assert config['volumes']['postgres']['name'] == 'prior-shared_postgres'
    services = config['services']
    assert services['database']['environment']['POSTGRES_DB'] == 'prior_catalog'
    for name in ('api', 'query-worker', 'analysis-worker', 'user-code'):
        assert services[name]['environment']['FRAUD_BUSTER_ARTIFACT_ROOT'] == '/srv/prior/artifacts'
        assert any(v['target'] == '/srv/prior/artifacts' for v in services[name]['volumes'])
    assert services['analysis-worker']['environment']['FRAUD_BUSTER_ANALYSIS_MANIFEST'] == '/srv/prior/reviewed-analysis.json'
    assert services['dagster-daemon']['environment']['DAGSTER_HOME'] == '/srv/prior/dagster'
    del env['FRAUD_BUSTER_ANALYSIS_MANIFEST_SHA256']
    refused=subprocess.run(command,env=env,capture_output=True,text=True)
    assert refused.returncode!=0 and 'FRAUD_BUSTER_ANALYSIS_MANIFEST_SHA256' in refused.stderr
