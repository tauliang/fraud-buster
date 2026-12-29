"""Opt-in shared analysis from reviewed count inputs; no live capability approval."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import platform
import re
from threading import Event
from uuid import UUID

import duckdb
import psycopg
from psycopg.rows import dict_row
from dagster import Definitions, in_process_executor, job, mem_io_manager, op

from fraud_buster.catalog.publication import PublicationManifest, _validate_outputs, prepare_snapshot
from fraud_buster.contracts.errors import CapabilityBlocked, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.detection.batch import evaluate_rule_snapshot
from fraud_buster.detection.registry import validate_rule
from fraud_buster.evidence.bundles import package_evidence
from fraud_buster.evidence.contracts import SourceEvidence
from fraud_buster.features.contracts import CountInput, RunContext
from fraud_buster.features.monthly import artifact_path, build_count_features
from fraud_buster.jobs.dispatcher import DISPATCH_FENCE, DagsterLauncher
from fraud_buster.jobs.reconcile import claim_recovery_attempt, observe_executor, reconcile_run, renew_recovery_lease
from fraud_buster.jobs.requests import TERMINAL
from fraud_buster.operations.startup import load_settings
from fraud_buster.pipelines.definitions import defs as count_definitions
from fraud_buster.runtime.build_context import claim_build, root_for
from fraud_buster.storage.artifacts import commit_artifact, verify_artifact

JOB_NAME='qualified_shared_analysis'
MAX_MANIFEST_BYTES=64*1024**2
ATTEMPT_FIELDS=('execution_id','run_key','input_hash','owner_token','attempt')


def mapping_key(resolved):
    """Exclude only the newly assigned request UUID from the reviewed input key."""
    return canonical_id('reviewed_analysis_inputs',{k:v for k,v in resolved.items() if k!='request_id'})


def load_operator_manifest(path, expected_sha256):
    path=Path(path)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError('Operator manifest must be an existing absolute regular file')
    if not re.fullmatch('[0-9a-f]{64}',expected_sha256) or path.stat().st_size>MAX_MANIFEST_BYTES:
        raise ValueError('Explicit manifest digest and bounded input required')
    payload=path.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=expected_sha256:
        raise IntegrityFailure('Reviewed operator manifest checksum differs')
    data=json.loads(payload)
    if not isinstance(data,dict) or set(data)!={'contract_version','entries'} or data['contract_version']!=1 or not isinstance(data['entries'],list):
        raise ValueError('Operator manifest contract is invalid')
    keys=[]
    for entry in data['entries']:
        if not isinstance(entry,dict) or set(entry)!={'input_key','approval','inputs','context','sources','rule'}:
            raise ValueError('Operator entries cannot contain code or extra fields')
        approval=entry['approval']
        if (not isinstance(approval,dict) or set(approval)!={'reviewer','evidence_hash'} or
            not isinstance(approval['reviewer'],str) or not approval['reviewer'].strip() or
            not re.fullmatch('[0-9a-f]{64}',approval['evidence_hash']) or
            not re.fullmatch('[0-9a-f]{64}',entry['input_key'])):
            raise ValueError('Retained operator review identity and evidence hash required')
        keys.append(entry['input_key'])
    if len(set(keys))!=len(keys):raise ValueError('Reviewed input entries must be unique')
    return data


def _binding(resolved, inputs, context, rule, sources):
    data=CountInput.model_validate(inputs).model_dump()
    run=RunContext.model_validate(context).model_dump()
    actual_rule=validate_rule(rule)
    parsed=[SourceEvidence.model_validate(source).model_dump() for source in sources]
    if (resolved.get('endpoint')!='analysis' or resolved.get('reference_ids') or
        run['revision_ids']!=resolved['revision_ids'] or run['reference_ids']!=resolved['reference_ids'] or
        data['ledger']['scope']!=resolved['scope'] or actual_rule['rule_id']!='R001' or
        resolved['rules']!=[{k:actual_rule[k] for k in ('rule_id','rule_hash','config_hash')}] or
        resolved['rule_versions']!=[actual_rule]):
        raise IntegrityFailure('Reviewed analysis differs from accepted scope, sources or rule')
    if data['capability']['status']!='available' or not data['foundation_checks'] or any(v!='passed' for v in data['foundation_checks'].values()):
        raise CapabilityBlocked('Operator count input is not qualified')
    revisions={record['revision_id']:record['provenance'] for record in resolved['revisions']}
    if sorted(s['revision_id'] for s in parsed)!=resolved['revision_ids']:
        raise IntegrityFailure('Original source inventory differs from accepted revisions')
    for source in parsed:
        provenance=revisions[source['revision_id']]
        if any(source['artifact'][key]!=provenance[field] for key,field in
               [('sha256','artifact_hash'),('uri','artifact_uri'),('bytes','observed_bytes')]):
            raise IntegrityFailure('Original source artifact differs from accepted provenance')
    return data,run,actual_rule,parsed


def prepare_request(resolved, entry, attempt, settings):
    if entry['input_key']!=mapping_key(resolved):raise IntegrityFailure('Operator mapping does not cover accepted inputs')
    if attempt['input_hash']!=canonical_id('dispatch_inputs',resolved):raise IntegrityFailure('Attempt input fence differs')
    run=deepcopy(entry['context'])
    run.update(run_id=attempt['execution_id'],owner_token=attempt['owner_token'],attempt=attempt['attempt'],
               build_root=str(settings['build_root']),artifact_root=str(settings['artifact_root']),owned_attempt=False)
    data,run,rule,sources=_binding(resolved,entry['inputs'],run,entry['rule'],entry['sources'])
    limits=run['resource_limits']
    if (limits['threads']>settings.get('analytics_threads',4) or
        limits['memory_mb']*1_000_000>settings['analytics_memory_limit_bytes'] or
        limits['spill_mb']*1_000_000>settings['spill_limit_bytes']):
        raise ValueError('Reviewed resource limits exceed deployment budgets')
    if (run['dependency_lock_hash']!=hashlib.sha256(Path('uv.lock').read_bytes()).hexdigest() or
        run['runtime_version']!=platform.python_version()):
        raise IntegrityFailure('Reviewed dependency/runtime identity differs from deployment')
    allowed={str(Path(settings['artifact_root']).resolve())}
    if settings.get('raw_root'):allowed.add(str(Path(settings['raw_root']).resolve()))
    if data['facts']['root']!=str(Path(settings['artifact_root']).resolve()) or any(s['artifact']['root'] not in allowed for s in sources):
        raise IntegrityFailure('Operator inputs escape configured immutable stores')
    return {'contract_version':1,'resolved':resolved,'input_key':entry['input_key'],'approval':entry['approval'],
            'attempt':{k:attempt[k] for k in ATTEMPT_FIELDS},'inputs':data,'context':run,'rule':rule,'sources':sources}


def _private_directory(prepared):
    run=RunContext.model_validate(prepared['context'])
    root=Path(run.build_root)
    for name in ('shared-analysis',str(UUID(run.run_id))):
        root=root/name;root.mkdir(mode=0o700,exist_ok=True)
        if root.is_symlink() or not root.is_dir():raise IntegrityFailure('Private execution directory is unsafe')
    return root


def completion_path(prepared):
    return _private_directory(prepared)/'completion.json'


def _read(path):
    if path.is_symlink() or path.stat().st_size>MAX_MANIFEST_BYTES:raise IntegrityFailure('Private execution receipt is unsafe')
    return json.loads(path.read_bytes())


def _immutable_json(path, payload):
    encoded=canonical_json(payload)
    try:fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    except FileExistsError:
        if path.is_symlink() or path.read_bytes()!=encoded:raise IntegrityFailure('Execution receipt conflicts with pinned inputs')
    else:
        with os.fdopen(fd,'wb') as stream:
            stream.write(encoded);stream.flush();os.fsync(stream.fileno())
    return hashlib.sha256(encoded).hexdigest()


def _load_completion(prepared):
    try:
        receipt=_read(completion_path(prepared))
        if receipt['attempt']!=prepared['attempt']:raise IntegrityFailure('Completion belongs to another owner')
        publication=PublicationManifest.model_validate(receipt['completion']).model_dump()
        expected=prepared['context']|{'build_root':str(root_for(prepared['context'])),'owned_attempt':True}
        if (publication['run_id']!=prepared['attempt']['execution_id'] or
            publication['context']['batch_context']['feature_context']!=expected):
            raise IntegrityFailure('Completion differs from the pinned attempt or configuration')
        payload={k:v for k,v in publication.items() if k not in {'manifest_hash','manifest_artifact'}}
        if (publication['manifest_hash']!=canonical_id('publication_manifest',payload) or
            not verify_artifact(publication['manifest_artifact']) or
            artifact_path(publication['manifest_artifact']).read_bytes()!=canonical_json(payload)):
            raise IntegrityFailure('Closed shared completion seal differs')
        _validate_outputs(publication)
        return publication
    except (KeyError,TypeError,ValueError,OSError) as exc:
        raise IntegrityFailure('Closed shared completion is unavailable or invalid') from exc


def produce_completion(prepared):
    """Prepare verified immutable outputs; only the fenced reconciler commits them."""
    data,run,rule,sources=_binding(prepared['resolved'],prepared['inputs'],prepared['context'],prepared['rule'],prepared['sources'])
    if prepared['attempt']['input_hash']!=canonical_id('dispatch_inputs',prepared['resolved']):raise IntegrityFailure('Producer input fence differs')
    if completion_path(prepared).exists():return _load_completion(prepared)
    with claim_build(run,input_hash=prepared['attempt']['input_hash']) as owner:
        run=run|{'build_root':str(owner.root),'owned_attempt':True}
        features=build_count_features(data,run)
        batch={'feature_context':run,'feature_manifest_hash':canonical_id('feature_manifest',features),
               'rule':rule,'capability':data['capability'],'quality_ledger':data['ledger']}
        evaluation=evaluate_rule_snapshot(features,batch)
        if evaluation['outcome']=='failed':raise IntegrityFailure('Qualified rule execution failed')
        context={'feature_manifest':features,'batch_context':batch,'count_input':data,'sources':sources,
                 'artifact_root':run['artifact_root'],'build_root':str(owner.root),'preview_limit':1000}
        bundles=[package_evidence(candidate,context) for candidate in evaluation['candidates']]
        by_signal={bundle['signal_id']:bundle['bundle_id'] for bundle in bundles}
        staged=owner.root/'analysis.duckdb'
        staged.unlink(missing_ok=True)
        with duckdb.connect(str(staged),config={'threads':run['resource_limits']['threads'],
            'memory_limit':f"{run['resource_limits']['memory_mb']}MB",'max_temp_directory_size':f"{run['resource_limits']['spill_mb']}MB"}) as writer:
            writer.execute('CREATE TABLE signal_index(signal_id VARCHAR,bundle_id VARCHAR,payload_json VARCHAR)')
            writer.execute('CREATE TABLE evaluation_index(evaluation_id VARCHAR,payload_json VARCHAR)')
            for candidate in evaluation['candidates']:
                writer.execute('INSERT INTO signal_index VALUES (?,?,?)',[candidate['signal_id'],by_signal[candidate['signal_id']],canonical_json(candidate).decode()])
            writer.execute('INSERT INTO evaluation_index VALUES (?,?)',[evaluation['evaluation_id'],canonical_json(evaluation).decode()])
        artifact=commit_artifact(staged,Path(run['artifact_root']),hashlib.sha256(staged.read_bytes()).hexdigest())
        publication=prepare_snapshot(artifact,context,bundles,run['run_id'])
        _immutable_json(completion_path(prepared),{'attempt':prepared['attempt'],'completion':publication})
        return publication


@op(config_schema={'descriptor':str,'sha256':str})
def shared_analysis_op(context):
    path=Path(context.op_config['descriptor'])
    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=context.op_config['sha256']:
        raise IntegrityFailure('Queued execution descriptor differs from pinned inputs')
    produce_completion(_read(path))


@job(name=JOB_NAME,executor_def=in_process_executor,resource_defs={'io_manager':mem_io_manager})
def shared_analysis_job():
    shared_analysis_op()


defs=Definitions.merge(count_definitions,Definitions(jobs=[shared_analysis_job]))


class _OriginInstance:
    def __init__(self,instance,remote):self.instance=instance;self.remote=remote
    def __getattr__(self,name):return getattr(self.instance,name)
    def create_run_for_job(self,job_def,**kwargs):
        return self.instance.create_run_for_job(job_def,remote_job_origin=self.remote.get_remote_origin(),
            job_code_origin=self.remote.get_python_origin(),**kwargs)


def _launcher(instance,workspace,config):
    request=workspace.create_request_context()
    names=request.code_location_names
    if len(names)!=1:raise ValueError('One explicit shared code location required')
    location=request.get_code_location(names[0])
    repositories=location.get_repositories()
    if len(repositories)!=1:raise ValueError('One explicit shared repository required')
    remote=next(iter(repositories.values())).get_full_job(JOB_NAME)
    if remote.computed_job_snapshot_id!=shared_analysis_job.get_job_snapshot_id():raise IntegrityFailure('Shared job graph differs from the fixed adapter')
    return DagsterLauncher(_OriginInstance(instance,remote),shared_analysis_job,lambda _:config,
        lambda run:instance.submit_run(run.run_id,workspace.create_request_context()))


def _finish(connection,identity,status,code):
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('SELECT status,error_code,cancel_requested FROM analysis_request WHERE request_id=%s FOR UPDATE',(identity,))
        current=cursor.fetchone()
        if current['status'] in TERMINAL:
            return {'status':current['status'],'request_id':str(identity),'error_code':current['error_code']}
        if current['cancel_requested']:status='cancelled';code=None
        cursor.execute('UPDATE analysis_request SET status=%s,stage=%s,error_code=%s,completed_at=now() WHERE request_id=%s',
                           (status,status,code,identity))
        cursor.execute('UPDATE request_outbox SET status=%s,error_code=%s WHERE request_id=%s',
                       ('cancelled' if status=='cancelled' else 'acked',code,identity))
    return {'status':status,'request_id':str(identity),'error_code':code}


def _block(connection,row,instance,code):
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT run_key FROM recovery_attempt WHERE request_id=%s AND state='active'",(row['request_id'],))
        active=cursor.fetchone()
    if active:
        launcher=DagsterLauncher(instance,shared_analysis_job,lambda _: {},lambda _:None) if instance is not None else None
        if launcher is None or not launcher.cancel_run(active['run_key'],row['resolved']):
            connection.execute("UPDATE analysis_request SET stage='blocked_inputs',error_code=%s WHERE request_id=%s AND status IN ('queued','dispatched','running')",
                               (code,row['request_id']))
            return {'status':'blocked_pending_executor','request_id':str(row['request_id']),'error_code':code}
    return _finish(connection,row['request_id'],'blocked',code)


def work_once(connection,settings,manifest,*,instance=None,workspace=None):
    if not connection.execute('SELECT pg_try_advisory_lock(%s)',(DISPATCH_FENCE,)).fetchone()[0]:return {'status':'busy'}
    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("SELECT * FROM analysis_request WHERE endpoint='analysis' AND status IN ('queued','dispatched','running') ORDER BY requested_at LIMIT 1")
            row=cursor.fetchone()
        if row is None:return {'status':'idle'}
        entry=next((entry for entry in manifest['entries'] if entry['input_key']==mapping_key(row['resolved'])),None)
        if entry is None:return _block(connection,row,instance,'operator_mapping_required')
        if instance is None or workspace is None:raise ValueError('Persistent Dagster and trusted workspace required')
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute('SELECT *,lease_until>now() AS live FROM recovery_attempt WHERE request_id=%s',(row['request_id'],))
            existing=cursor.fetchone()
        if existing and existing['state']=='active':
            attempt={k:str(existing[k]) if isinstance(existing[k],UUID) else existing[k] for k in ATTEMPT_FIELDS}
            state=observe_executor(instance,attempt)
            if not existing['live'] and state['status'] in {'missing','failure','canceled'}:
                result=reconcile_run(connection,str(row['request_id']),state,{})
                return {'status':result['action'],'request_id':str(row['request_id'])}
            renew_recovery_lease(connection,str(row['request_id']),attempt['owner_token'])
        else:attempt=claim_recovery_attempt(connection,str(row['request_id']))
        try:prepared=prepare_request(row['resolved'],entry,attempt,settings)
        except (ValueError,IntegrityFailure,CapabilityBlocked):return _block(connection,row,instance,'operator_input_unqualified')
        try:
            descriptor=_private_directory(prepared)/'input.json'
            digest=_immutable_json(descriptor,prepared)
        except (OSError,IntegrityFailure):return _block(connection,row,instance,'operator_input_conflict')
        config={'ops':{'shared_analysis_op':{'config':{'descriptor':str(descriptor),'sha256':digest}}}}
        try:
            launcher=_launcher(instance,workspace,config)
            launcher.ensure_run(attempt['run_key'],row['resolved'])
            if row['cancel_requested']:launcher.cancel_run(attempt['run_key'],row['resolved'])
            state=observe_executor(instance,attempt)
        except IntegrityFailure:return _finish(connection,row['request_id'],'failed','analysis_identity_conflict')
        except Exception:
            connection.execute("UPDATE analysis_request SET stage='dispatch_retry',error_code='analysis_executor_unavailable' WHERE request_id=%s AND status IN ('queued','dispatched','running')",(row['request_id'],))
            return {'status':'retryable','request_id':str(row['request_id']),'error_code':'analysis_executor_unavailable'}
        try:
            outputs={'completion':_load_completion(prepared)} if state['status']=='success' else {}
            result=reconcile_run(connection,str(row['request_id']),state,outputs)
        except IntegrityFailure:return _finish(connection,row['request_id'],'failed','analysis_completion_invalid')
        return {'status':'complete' if result['action'] in {'resume_publication','already_published'} else result['action'],
                'request_id':str(row['request_id'])}
    finally:connection.execute('SELECT pg_advisory_unlock(%s)',(DISPATCH_FENCE,))


def serve(settings,manifest,instance,workspace,stop,connection_factory):
    while not stop.is_set():
        with connection_factory() as connection:
            result=work_once(connection,settings,manifest,instance=instance,workspace=workspace)
            if result['status']!='idle':print(json.dumps(result),flush=True)
        stop.wait(2)


def main():
    from dagster import DagsterInstance
    from dagster._core.workspace.context import WorkspaceProcessContext
    from dagster._core.workspace.load_target import WorkspaceFileTarget
    import signal
    settings,_=load_settings(os.environ)
    manifest=load_operator_manifest(os.environ['FRAUD_BUSTER_ANALYSIS_MANIFEST'],os.environ['FRAUD_BUSTER_ANALYSIS_MANIFEST_SHA256'])
    stop=Event()
    signal.signal(signal.SIGTERM,lambda *_:stop.set());signal.signal(signal.SIGINT,lambda *_:stop.set())
    with DagsterInstance.get() as instance:
        with WorkspaceProcessContext(instance,WorkspaceFileTarget([os.environ.get('FRAUD_BUSTER_ANALYSIS_WORKSPACE','/app/workspace.yaml')])) as workspace:
            serve(settings,manifest,instance,workspace,stop,
                  lambda:psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True))


if __name__=='__main__':main()
