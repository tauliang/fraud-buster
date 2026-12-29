"""Bounded local IO shared by investigation stages; never fetch caller URLs."""
from contextlib import contextmanager
import hashlib,json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer, Event, Thread
import psutil
import duckdb
from fraud_buster.contracts.identity import canonical_json
from fraud_buster.investigations.contracts import Settings,validate_manifest
from fraud_buster.storage.artifacts import commit_artifact,verify_artifact
from fraud_buster.storage.mounts import artifact_path


def digest(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def config(protocol):
    p=validate_manifest(protocol)
    if p['stage']!='protocol' or p['state']!='complete':raise ValueError('Verified protocol required')
    return p['payload']['config']


def artifacts(value):
    found={}
    def walk(item):
        if isinstance(item,dict):
            if {'root','uri','sha256','bytes','state'}<=item.keys():found[(item['root'],item['sha256'])]=item
            else:
                for x in item.values():walk(x)
        elif isinstance(item,list):
            for x in item:walk(x)
    walk(value)
    return list(found.values())


def require_inputs(protocol,*values):
    validate_manifest(protocol)
    for value in values:
        m=validate_manifest(value)
        if m['state']!='complete' or m['config_hash']!=protocol['config_hash']:raise ValueError('Unqualified or mismatched stage input')
        if any(not verify_artifact(a) for a in artifacts(m)):raise ValueError('Stage artifact integrity failed')


def store(path,root):return commit_artifact(Path(path).resolve(),Path(root),digest(path))


def store_json(value,settings):
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        path=Path(folder)/'data.json';path.write_bytes(canonical_json(value))
        return store(path,settings['artifact_root'])


def load_json(artifact):
    if not verify_artifact(artifact):raise ValueError('JSON artifact integrity failed')
    if artifact['bytes']>64*1024**2:raise ValueError('JSON artifact exceeds budget')
    return json.loads(artifact_path(artifact).read_bytes())


def literal(value):return "'"+str(value).replace("'","''")+"'"


def parquet_sql(items):
    if not items:raise ValueError('Parquet population is empty')
    return 'read_parquet(['+','.join(literal(artifact_path(a)) for a in items)+'],union_by_name=true)'


def process_rss():return psutil.Process().memory_info().rss


@contextmanager
def engine(settings,folder,metrics=None):
    s=Settings.model_validate(settings)
    if process_rss()>8*1024**3:raise ValueError('Investigation process memory budget exceeded')
    with duckdb.connect(config={'threads':s.threads,'memory_limit':f'{s.memory_mb}MB',
        'temp_directory':str(Path(folder)/'spill'),'max_temp_directory_size':f'{s.spill_mb}MB',
        'autoinstall_known_extensions':False,'autoload_known_extensions':False}) as db:
        stats=metrics if metrics is not None else {}
        stats['peak_rss_bytes']=process_rss();stopped=Event();exceeded=Event()
        def monitor():
            while not stopped.wait(0.1):
                stats['peak_rss_bytes']=max(stats['peak_rss_bytes'],process_rss())
                if stats['peak_rss_bytes']>8*1024**3:exceeded.set();db.interrupt();return
        watcher=Thread(target=monitor,daemon=True);watcher.start()
        timer=Timer(s.timeout_seconds,db.interrupt);timer.daemon=True;timer.start()
        try:
            yield db
            if exceeded.is_set():raise ValueError('Investigation process memory budget exceeded')
        finally:
            timer.cancel();stopped.set();watcher.join(timeout=1)
            stats['peak_rss_bytes']=max(stats['peak_rss_bytes'],process_rss())


def copy_table(db,query,path):
    db.execute(f'COPY ({query}) TO {literal(path)} (FORMAT PARQUET,COMPRESSION ZSTD,ROW_GROUP_SIZE 65536)')
