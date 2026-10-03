"""Five concurrent readers measured while a real operator build runs."""
from concurrent.futures import ThreadPoolExecutor
import math
from threading import Barrier,Event,Thread
from time import monotonic
from fiscal_sentry.catalog.publication import PublicationManifest,_validate_outputs
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.storage.artifacts import verify_artifact


def benchmark_pilot(build,lookup,settings):
    users=settings.get('users');reads=settings.get('reads_per_user');timeout=settings.get('timeout_seconds')
    if not callable(build) or not callable(lookup) or users!=5 or type(reads)!=int or not 1<=reads<=100 or type(timeout) not in (int,float) or not 0<timeout<=14400 or not settings.get('basis_id'):raise ValueError('Benchmark requires five users and bounded work')
    started=Event();finished=Event();cancel=Event();output=[];errors=[];start=monotonic()
    def worker():
        try:output.append(build(started,cancel))
        except Exception:errors.append('build_failed')
        finally:finished.set()
    Thread(target=worker,daemon=True).start()
    report={'basis_id':settings['basis_id'],'users':5,'requests':0,'state':'failed','p95_seconds':None,
            'pipeline_seconds':None,'all_reads_overlap_build':False,'published_completion_verified':False,'error_code':None}
    if not started.wait(timeout):cancel.set();return report|{'error_code':'build_start_timeout'}
    barrier=Barrier(users);durations=[];overlaps=[]
    def reader():
        barrier.wait(timeout=timeout)
        for _ in range(reads):
            during=not finished.is_set();before=monotonic()
            lookup()
            durations.append(monotonic()-before);overlaps.append(during and not finished.is_set())
    try:
        with ThreadPoolExecutor(max_workers=users) as pool:
            futures=[pool.submit(reader) for _ in range(users)]
            for future in futures:future.result(timeout=max(.001,timeout-(monotonic()-start)))
    except Exception:cancel.set();return report|{'error_code':'lookup_failed_or_timeout'}
    if not finished.wait(max(0,timeout-(monotonic()-start))):cancel.set();return report|{'error_code':'pipeline_timeout'}
    if errors or not output:return report|{'error_code':'build_failed'}
    duration=output[0].get('pipeline_seconds',monotonic()-start)
    try:
        completion=PublicationManifest.model_validate(output[0]['completion']).model_dump()
        if completion['manifest_hash']!=canonical_id('publication_manifest',{k:v for k,v in completion.items() if k not in ('manifest_hash','manifest_artifact')}):raise ValueError('Completion seal mismatch')
        if not verify_artifact(completion['manifest_artifact']) or artifact_path(completion['manifest_artifact']).read_bytes()!=canonical_json({k:v for k,v in completion.items() if k not in ('manifest_hash','manifest_artifact')}):raise ValueError('Completion object mismatch')
        _validate_outputs(completion)
        expected=set(settings.get('expected_source_hashes',[]))
        observed={s['artifact']['sha256'] for s in completion['context']['sources']}
        if expected and not expected<=observed:raise ValueError('Completion omits pinned full sources')
    except Exception:return report|{'error_code':'publication_completion_unverified'}
    ordered=sorted(durations)
    return report|{'state':'measured','requests':len(durations),'p95_seconds':ordered[math.ceil(.95*len(ordered))-1],
                   'pipeline_seconds':duration,'all_reads_overlap_build':bool(overlaps) and all(overlaps),
                   'published_completion_verified':True,'completion_snapshot_id':completion['snapshot_id'],
                   'resource_measurements':output[0].get('resource_measurements')}
