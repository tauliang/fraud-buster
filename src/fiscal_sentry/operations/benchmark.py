"""Five concurrent readers measured while a real operator build runs."""
import multiprocessing
import cloudpickle
from queue import Empty
import math
from threading import Event,Thread
from time import monotonic
from fiscal_sentry.catalog.publication import PublicationManifest,_validate_outputs
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.storage.artifacts import verify_artifact
from fiscal_sentry.operations.reader import run_reader
from fiscal_sentry.operations.acceptance import acceptance_basis


def benchmark_pilot(build,lookup,settings):
    users=settings.get('users');reads=settings.get('reads_per_user');timeout=settings.get('timeout_seconds')
    if not callable(build) or not callable(lookup) or users!=5 or type(reads)!=int or not 1<=reads<=100 or type(timeout) not in (int,float) or not 0<timeout<=14400 or not settings.get('basis_id'):raise ValueError('Benchmark requires five users and bounded work')
    context=multiprocessing.get_context('spawn')
    ready=context.Queue();results=context.Queue();release=context.Event();read_cancel=context.Event();build_finished=context.Event()
    started=Event();finished=Event();cancel=Event();output=[];errors=[];start=monotonic();deadline=start+timeout
    report={'basis_id':settings['basis_id'],'users':5,'requests':0,'state':'failed','p95_seconds':None,
            'pipeline_seconds':None,'all_reads_overlap_build':False,'published_completion_verified':False,'error_code':None}
    try:payload=cloudpickle.dumps(lookup)
    except Exception:return report|{'error_code':'lookup_serialization_failed'}
    processes=[];durations=[];overlaps=[];build_duration=[]
    def worker():
        begin=monotonic()
        try:output.append(build(started,cancel))
        except Exception:errors.append('build_failed')
        finally:build_duration.append(monotonic()-begin);finished.set();build_finished.set()
    try:
        for _ in range(users):
            if monotonic()>=deadline:return report|{'error_code':'reader_start_timeout'}
            process=context.Process(target=run_reader,args=(payload,ready,release,read_cancel,build_finished,results,reads),daemon=True)
            process.start();processes.append(process)
        for _ in range(users):
            if not ready.get(timeout=max(.001,deadline-monotonic())):return report|{'error_code':'reader_start_failed'}
        Thread(target=worker,daemon=True).start()
        if not started.wait(max(0,deadline-monotonic())):return report|{'error_code':'build_start_timeout'}
        release.set()
        for _ in range(users):
            status,times,during=results.get(timeout=max(.001,deadline-monotonic()))
            if status!='complete':return report|{'error_code':'lookup_failed'}
            durations.extend(times);overlaps.extend(during)
        if not finished.wait(max(0,deadline-monotonic())):return report|{'error_code':'pipeline_timeout'}
        if errors or not output:return report|{'error_code':'build_failed'}
    except Empty:return report|{'error_code':'lookup_timeout'}
    finally:
        # No executor-context join: interrupt all owned readers together, even
        # when a lookup ignores cancellation or drip-feeds a network response.
        cancel.set();read_cancel.set();release.set()
        for process in processes:
            if process.is_alive():process.terminate()
        cleanup_deadline=monotonic()+.2
        for process in processes:
            process.join(timeout=max(0,cleanup_deadline-monotonic()))
            if process.is_alive():process.kill()
        for queue in (ready,results):queue.cancel_join_thread();queue.close()
    duration=output[0].get('pipeline_seconds',build_duration[0])
    try:
        completion=PublicationManifest.model_validate(output[0]['completion']).model_dump()
        if completion['manifest_hash']!=canonical_id('publication_manifest',{k:v for k,v in completion.items() if k not in ('manifest_hash','manifest_artifact')}):raise ValueError('Completion seal mismatch')
        if not verify_artifact(completion['manifest_artifact']) or artifact_path(completion['manifest_artifact']).read_bytes()!=canonical_json({k:v for k,v in completion.items() if k not in ('manifest_hash','manifest_artifact')}):raise ValueError('Completion object mismatch')
        _validate_outputs(completion)
        expected=set(settings.get('expected_source_hashes',[]))
        observed={s['artifact']['sha256'] for s in completion['context']['sources']}
        if expected and not expected<=observed:raise ValueError('Completion omits pinned full sources')
    except Exception:return report|{'error_code':'publication_completion_unverified'}
    basis=settings['basis_id']
    if settings.get('qualification_sources') is not None:
        basis=acceptance_basis(completion,settings['qualification_sources'],settings['qualification_settings'])
    ordered=sorted(durations)
    return report|{'state':'measured','basis_id':basis,'completion':completion,'requests':len(durations),'p95_seconds':ordered[math.ceil(.95*len(ordered))-1],
                   'pipeline_seconds':duration,'all_reads_overlap_build':bool(overlaps) and all(overlaps),
                   'published_completion_verified':True,'completion_snapshot_id':completion['snapshot_id'],
                   'resource_measurements':output[0].get('resource_measurements')}
