"""Measured source qualification and explicit, evidence-dependent pilot gates."""
import hashlib
import math
from pathlib import Path
import platform
import resource
import re
import tempfile
from threading import Event,Timer
from time import monotonic

import duckdb
import psutil
import pyarrow.parquet as pq

from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.evidence.verify import recompute
from fiscal_sentry.jobs.query_worker import _execute
from fiscal_sentry.operations.acceptance import acceptance_basis,closed_publication
from fiscal_sentry.storage.artifacts import verify_artifact
from fiscal_sentry.features.monthly import artifact_path
import json

BASELINES={
 'hcpcs':(238015729,3072545478,'f646d426126638dd0177cb14a86bfe7d7e9ed6b081a3e1c270bfe5070fb3fb94','2026-02-09'),
 'ndc':(21515000,234635252,'a8fe08f7bde9cb4090df1c9795428b57680f0ad643b9371dbf1490e871b7c782','2026-07-24'),
 'enrollment':(65970112,195945074,'c763c53946e5f8822e46db47d2cbd0de09c153c6b7045b57504c461afa2ce92a','2026-07-24'),
 'revoked':(7547,199274,'4e70cc64f1a8a3a091e6d7332566219f031897aa8ab15421d11e2136b80b4f43','2026-03-02')}


def run_bounded_query(statement,values,budget,folder):
    """Operator-only harness for the same bounded executor used by query jobs."""
    if set(budget)!={'timeout_seconds','row_limit','byte_limit'} or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in budget.values()):raise ValueError('Positive query budgets required')
    try:
        path,rows,size,truncated=_execute(statement,values,budget,Path(folder))
        return {'state':'truncated' if truncated else 'complete','rows':rows,'bytes':size,
                'limit_reason':'row_or_output_budget' if truncated else None}
    except (TimeoutError,duckdb.Error,OSError) as exc:
        return {'state':'failed','rows':None,'bytes':None,'limit_reason':'timeout' if isinstance(exc,TimeoutError) else 'execution_failed'}


def _hash(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        while block:=stream.read(1024**2):digest.update(block)
    return digest.hexdigest()


def _quoted(name):return '"'+name.replace('"','""')+'"'


def _scan(connection,path,source,timeout):
    fields=pq.ParquetFile(path).schema_arrow.names
    npi=source.get('npi_columns',[])
    if any(col not in fields for col in npi):raise ValueError('Pinned NPI column missing')
    expressions=['count(*)','sum(hash('+','.join(_quoted(c) for c in fields)+'))']
    for col in npi:
        q=_quoted(col)
        expressions.extend([f'count(*) FILTER (WHERE {q} IS NULL)',
          f"count(*) FILTER (WHERE {q} IS NOT NULL AND NOT regexp_full_match(CAST({q} AS VARCHAR),'[0-9]{{10}}'))"])
    expired=Event();start=monotonic()
    def interrupt():expired.set();connection.interrupt()
    timer=Timer(timeout,interrupt);timer.daemon=True;timer.start()
    try:row=connection.execute('SELECT '+','.join(expressions)+' FROM read_parquet(?)',[str(path)]).fetchone()
    except duckdb.Error:
        if expired.is_set():raise TimeoutError from None
        raise
    finally:timer.cancel();timer.join()
    return {'rows':row[0],'cell_scan_checksum':str(row[1]),'seconds':monotonic()-start,
            'npi_nulls':{c:row[2+2*i] for i,c in enumerate(npi)},'npi_invalid':{c:row[3+2*i] for i,c in enumerate(npi)}}



def _profile(connection,path,source,timeout):
    fields=pq.ParquetFile(path).schema_arrow
    expressions={};npi=source.get('npi_columns',[])
    for i,col in enumerate(npi):
        q='trim(CAST('+_quoted(col)+' AS VARCHAR))'
        expressions['blank_'+str(i)]=f"count(*) FILTER (WHERE {q}='')"
        expressions['zero_'+str(i)]=f"count(*) FILTER (WHERE {q}='0000000000')"
        terms=[]
        for pos in range(1,11):
            digit=f'try_cast(substr({q},{pos},1) AS INTEGER)'
            terms.append(f'({digit}*2 - CASE WHEN {digit}*2>9 THEN 9 ELSE 0 END)' if pos%2 else digit)
        expressions['check_'+str(i)]=f"count(*) FILTER (WHERE regexp_full_match({q},'[12][0-9]{{9}}') AND (24+"+'+'.join(terms)+')%10<>0)'
    month=source.get('month_column');amount=source.get('amount_column')
    if month:
        expressions['minimum_month']='min('+_quoted(month)+')';expressions['maximum_month']='max('+_quoted(month)+')'
    if amount:
        q=_quoted(amount)
        expressions['amount_nonfinite']=f'count(*) FILTER (WHERE {q} IS NOT NULL AND NOT isfinite({q}))'
        expressions['amount_null']=f'count(*) FILTER (WHERE {q} IS NULL)'
        expressions['amount_negative']=f'count(*) FILTER (WHERE isfinite({q}) AND {q}<0)'
    declared=npi+source.get('grain_columns',[])+([month] if month else [])+([amount] if amount else [])
    if any(c not in fields.names for c in declared):raise ValueError('Pinned profile column missing')
    expired=Event()
    def interrupt():expired.set();connection.interrupt()
    timer=Timer(timeout,interrupt);timer.daemon=True;timer.start()
    try:
        data={}
        if expressions:
            row=connection.execute('SELECT '+','.join(expressions.values())+' FROM read_parquet(?)',[str(path)]).fetchone()
            data=dict(zip(expressions,row))
        grain=source.get('grain_columns')
        duplicates=None
        if grain:
            columns=','.join(_quoted(c) for c in grain)
            duplicates=connection.execute('SELECT coalesce(sum(n-1),0)::BIGINT FROM (SELECT count(*) n FROM read_parquet(?) GROUP BY '+columns+' HAVING count(*)>1)',[str(path)]).fetchone()[0]
        return {'schema':{field.name:str(field.type) for field in fields},'duplicate_grain_extra_rows':duplicates,
                'grain_columns':grain,'npi_blank':{col:data['blank_'+str(i)] for i,col in enumerate(npi)},
                'npi_zero':{col:data['zero_'+str(i)] for i,col in enumerate(npi)},
                'npi_check_digit_failed':{col:data['check_'+str(i)] for i,col in enumerate(npi)},
                **{k:data.get(k) for k in ('minimum_month','maximum_month','amount_nonfinite','amount_null','amount_negative')}}
    except duckdb.Error:
        if expired.is_set():raise TimeoutError from None
        raise
    finally:timer.cancel();timer.join()


def _source(source,settings):
    report={'key':source['key'],'release':source['release'],'expected_rows':source['rows'],
            'expected_sha256':source['sha256'],'observed_rows':None,'observed_sha256':None,'state':'failed','scans':[]}
    start=monotonic()
    try:
        path=Path(source['path'])
        if not path.is_absolute() or path.is_symlink() or not path.is_file():raise FileNotFoundError
        before=path.stat();digest=_hash(path);report['observed_sha256']=digest
        if digest!=source['sha256'] or before.st_size!=source['bytes']:
            return report|{'error_code':'source_integrity_mismatch','seconds':monotonic()-start}
        with tempfile.TemporaryDirectory(prefix='fiscal-qualify-') as scratch:
            config={'threads':settings['threads'],'memory_limit':str(settings['memory_mb'])+'MB',
                    'max_temp_directory_size':str(settings['spill_mb'])+'MB','temp_directory':scratch,
                    'autoinstall_known_extensions':False,'autoload_known_extensions':False}
            with duckdb.connect(':memory:',config=config) as connection:
                for phase in ('cold_engine','warm_engine'):
                    report['scans'].append({'phase':phase}|_scan(connection,path,source,settings['timeout_seconds']))
                report['profile']=_profile(connection,path,source,settings['timeout_seconds'])
                report['spill_bytes_at_completion']=sum(p.stat().st_size for p in Path(scratch).rglob('*') if p.is_file())
        after=path.stat()
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
            return report|{'error_code':'source_changed_during_scan','seconds':monotonic()-start}
        scans=report['scans']
        if scans[0]['rows']!=source['rows'] or scans[1]['rows']!=source['rows'] or scans[0]['cell_scan_checksum']!=scans[1]['cell_scan_checksum']:
            return report|{'error_code':'source_row_baseline_mismatch','seconds':monotonic()-start}
        report.update({'state':'verified','observed_rows':scans[0]['rows'],'npi_nulls':scans[0]['npi_nulls'],
                       'npi_invalid':scans[0]['npi_invalid'],'seconds':monotonic()-start,'error_code':None,
                       'os_cache':'uncontrolled; hash verification precedes first scan',
                       'conservation':{'original_rows':scans[0]['rows'],'diagnostic_rows':scans[0]['rows'],'excluded_rows':0},
                       'capabilities':{'monetary':'blocked','qualified_count_temporal':'requires_population_ledger','cross_program':'requires_program_policy'},
                       'process_peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if platform.system()=='Darwin' else 1024)})
    except FileNotFoundError:report.update(error_code='source_unavailable')
    except TimeoutError:report.update(error_code='source_scan_timeout')
    except duckdb.OutOfMemoryException:report.update(error_code='source_memory_limit')
    except duckdb.IOException:report.update(error_code='source_io_or_spill_limit')
    except (OSError,ValueError,duckdb.Error):report.update(error_code='source_scan_failed')
    report.setdefault('seconds',monotonic()-start)
    return report


def review_outcomes(sample):
    unavailable={'state':'unavailable','yield':None,'agreement':None,'mean_seconds':None,'reason':'independent_reviews_required'}
    if sample is None:return unavailable
    try:
        items=sample['items']
        if sample['independent'] is not True or not sample['session_id'] or not isinstance(items,list):raise ValueError
        leads=[i for i in items if i['kind']=='lead']
        if not 20<=len(leads)<=30 or not any(i['kind']=='control' for i in items) or not any(i['kind']=='borderline' for i in items):raise ValueError
        if len({i['sample_id'] for i in items})!=len(items) or len({i['evidence_id'] for i in items})!=len(items):raise ValueError
        times=[];agreement=0;supported=0
        for item in items:
            if item['kind'] not in ('lead','control','borderline') or len(item['evidence_id'])!=64:raise ValueError
            reviews=item['reviews']
            if len(reviews)!=2 or len({r['reviewer_id'] for r in reviews})!=2:raise ValueError
            for r in reviews:
                if not r['reviewer_id'] or r['decision'] not in ('supported','unsupported','uncertain') or type(r['seconds']) not in (int,float) or not math.isfinite(r['seconds']) or r['seconds']<=0:raise ValueError
                times.append(r['seconds'])
            agreement+=reviews[0]['decision']==reviews[1]['decision']
            supported+=item['kind']=='lead' and all(r['decision']=='supported' for r in reviews)
        return {'state':'measured','session_id':sample['session_id'],'lead_count':len(leads),'sample_count':len(items),
                'yield':supported/len(leads),'agreement':agreement/len(items),'mean_seconds':sum(times)/len(times),
                'interpretation':'Sample review support only; no fraud intent, referral or population fraud rate.'}
    except (KeyError,TypeError,ValueError):return unavailable|{'state':'invalid','reason':'review_contract_invalid'}


def qualify_pilot(manifest,settings):
    """Reverify inputs on every run; missing acceptance evidence remains blocked."""
    required={'memory_mb','spill_mb','threads','timeout_seconds','require_full_sources'}
    if not required<=settings.keys() or manifest.get('contract_version')!=1 or not isinstance(manifest.get('sources'),list) or not manifest['sources']:raise ValueError('Pinned sources and explicit resource budgets required')
    for name,ceiling in [('memory_mb',32768),('spill_mb',102400),('threads',4),('timeout_seconds',14400)]:
        if type(settings[name])!=int or not 1<=settings[name]<=ceiling:raise ValueError('Invalid resource ceiling')
    if settings['memory_mb']<64 or type(settings['require_full_sources'])!=bool:raise ValueError('Invalid memory/full-source policy')
    sources=manifest['sources']
    for s in sources:
        if not {'key','path','sha256','bytes','rows','release'}<=s.keys() or type(s['rows'])!=int or s['rows']<0 or type(s['bytes'])!=int or s['bytes']<0 or any(not isinstance(s[k],str) or not s[k] for k in ('key','path','sha256','release')) or not re.fullmatch('[0-9a-f]{64}',s['sha256']):raise ValueError('Invalid pinned source')
    if len({s['key'] for s in sources})!=len(sources):raise ValueError('Distinct source keys required')
    identity=canonical_id('pilot_qualification',{'manifest':manifest,'settings':{k:v for k,v in settings.items() if k!='output_root'}})
    reports=[_source(s,settings) for s in sources]
    full=({s['key'] for s in sources}==set(BASELINES) and all((s['rows'],s['bytes'],s['sha256'],s['release'])==BASELINES[s['key']] for s in sources))
    quality={'state':'verified' if (full or not settings['require_full_sources']) and all(r['state']=='verified' for r in reports) else 'failed','sources':reports,'full_baselines_match':full}
    publication=None;basis=None;publication_failed=False
    if manifest.get('publication') is not None:
        try:
            publication=closed_publication(manifest['publication'],sources)
            basis=acceptance_basis(publication,sources,settings)
        except Exception:publication_failed=True
    triggers=[]
    for bundle in manifest.get('trigger_bundles',[]):
        try:triggers.append({'bundle_id':bundle['bundle_id'],'state':'verified','result':recompute(bundle)})
        except Exception:triggers.append({'bundle_id':bundle.get('bundle_id'),'state':'failed','error_code':'trigger_not_reproducible'})
    benchmark=manifest.get('benchmark')
    # A report is evidence only for exactly this source identity set and resource profile.
    expected=basis
    performance={'state':'unavailable','p95_seconds':None,'pipeline_seconds':None,'reason':'overlapping_five_user_full_pipeline_benchmark_required'}
    if isinstance(benchmark,dict):
        valid=expected is not None and benchmark.get('basis_id')==expected and benchmark.get('completion_snapshot_id')==publication['snapshot_id'] and benchmark.get('state')=='measured' and benchmark.get('users')==5 and benchmark.get('all_reads_overlap_build') is True and benchmark.get('published_completion_verified') is True
        if valid:
            p95=benchmark.get('p95_seconds');duration=benchmark.get('pipeline_seconds')
            if type(p95) in (int,float) and math.isfinite(p95) and p95>=0 and type(duration) in (int,float) and math.isfinite(duration) and duration>0:
                performance={'state':'passed' if p95<=2 and duration<=14400 else 'missed','p95_seconds':p95,'pipeline_seconds':duration,'reason':None,'basis_id':expected}
    restore=manifest.get('restore',{})
    restore_gate={'state':'verified' if basis is not None and restore.get('basis_id')==basis and publication['snapshot_id'] in restore.get('restored_snapshot_ids',[]) and restore.get('state')=='verified' and restore.get('missing_referenced_artifacts')==[] and restore.get('case_hashes_match') is True and restore.get('event_hashes_match') is True and bool(restore.get('backup_id')) else 'unavailable'}
    review=review_outcomes(manifest.get('review'))
    review_matches=_review_matches(manifest.get('review'),publication,basis)
    trigger_matches=publication is not None and {t['bundle_id'] for t in triggers}=={b['bundle_id'] for b in publication['bundles']} and manifest.get('trigger_bundles')==publication['bundles']
    blockers=[]
    if basis is None:blockers.append('acceptance_basis')
    for name,passed in [('performance',performance['state']=='passed'),('restore',restore_gate['state']=='verified'),('triggers',trigger_matches and bool(triggers) and all(t['state']=='verified' for t in triggers)),('review',review['state']=='measured' and review_matches)]:
        if not passed:blockers.append(name)
    failed=publication_failed or quality['state']=='failed' or any(t['state']=='failed' for t in triggers) or review['state']=='invalid'
    return {'contract_version':1,'qualification_id':identity,'acceptance_basis_id':basis,'state':'failed' if failed else 'blocked' if blockers else 'qualified' if settings['require_full_sources'] else 'qualified_fixture',
            'qualification_mode':'full_source' if settings['require_full_sources'] else 'fixture','quality':quality,'performance':performance,'restore':restore_gate,'triggers':triggers,'review':review,'blockers':blockers,
            'hardware':{'architecture':platform.machine(),'logical_cpus':psutil.cpu_count(),'memory_bytes':psutil.virtual_memory().total},
            'budgets':{k:settings[k] for k in required},'fraud_rate':None}


def _review_matches(sample,publication,basis):
    if basis is None or not isinstance(sample,dict) or sample.get('basis_id')!=basis or sample.get('snapshot_id')!=publication['snapshot_id']:return False
    try:
        expected={item['evidence_id']:item for item in sample['items']}
        artifacts={artifact['sha256']:artifact for artifact in sample['evidence_artifacts']}
        if set(artifacts)!=set(expected):return False
        for key,artifact in artifacts.items():
            if artifact['bytes']>1024**2 or not verify_artifact(artifact):return False
            payload=json.loads(artifact_path(artifact).read_bytes())
            if payload.get('snapshot_id')!=publication['snapshot_id'] or payload.get('publication_manifest_hash')!=publication['manifest_hash'] or payload.get('sample_id')!=expected[key]['sample_id'] or payload.get('kind')!=expected[key]['kind'] or payload.get('scope')!=publication['context']['count_input']['ledger']['scope']:return False
        return True
    except (KeyError,TypeError,ValueError,OSError):return False
