"""Snapshot-consistent PostgreSQL backup and isolated evidence restore rehearsal."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.storage.artifacts import ArtifactManifest, commit_artifact, verify_artifact
from fiscal_sentry.storage.mounts import artifact_path, read_mounts


def _identity(dsn):
    values=conninfo_to_dict(dsn)
    return {k:values.get(k,'') for k in ('host','port','dbname')}


def _tool(command,dsn):
    values=conninfo_to_dict(dsn)
    env=os.environ.copy()
    for field,var in [('host','PGHOST'),('port','PGPORT'),('dbname','PGDATABASE'),('user','PGUSER'),('password','PGPASSWORD')]:
        if field in values:env[var]=values[field]
    result=subprocess.run(command,env=env,capture_output=True,timeout=3600)
    if result.returncode:raise IntegrityFailure('Database backup/restore tool failed')
    return result.stdout


def _rows(connection,schema,limit):
    connection.execute("SET LOCAL TIME ZONE 'UTC'")
    tables=connection.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s ORDER BY tablename",(schema,)).fetchall()
    result={}; remaining=limit
    for (table,) in tables:
        rows=connection.execute(sql.SQL('SELECT to_jsonb(t) FROM {}.{} t LIMIT %s').format(sql.Identifier(schema),sql.Identifier(table)),(remaining+1,)).fetchall()
        if len(rows)>remaining:raise ValueError('Backup inventory row budget exceeded')
        remaining-=len(rows)
        result[table]=[r[0] for r in rows]
    return result


def _hashes(rows):
    return {name:canonical_id('backup_table',{'rows':sorted(canonical_json(r).decode() for r in records)}) for name,records in rows.items()}


def _discover(value):
    if isinstance(value,dict):
        if {'root','uri','sha256','bytes','state','contract_version'} <= value.keys():
            yield ArtifactManifest.model_validate({k:value[k] for k in ArtifactManifest.model_fields}).model_dump()
        for child in value.values():yield from _discover(child)
    elif isinstance(value,list):
        for child in value:yield from _discover(child)


def _root_key(root):return canonical_id('restore_root',{'root':root})


def _seal(backup):return canonical_id('database_artifact_backup',{k:v for k,v in backup.items() if k!='backup_id'})


def backup_inventory(connection,settings):
    """Copy every complete referenced object while holding one exported DB snapshot.

    Backup roots must be private durable directories. Credentials never enter the
    manifest. A bounded inventory fails closed, never emits a partial backup.
    """
    root=Path(settings['backup_root']).resolve(strict=True)
    if not root.is_dir():raise ValueError('Backup root must be a directory')
    max_rows=settings.get('max_rows',1_000_000);max_artifacts=settings.get('max_artifacts',10000)
    if type(max_rows)!=int or max_rows<1 or type(max_artifacts)!=int or max_artifacts<1:raise ValueError('Positive inventory budgets required')
    with connection.transaction():
        connection.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        schema=connection.execute('SELECT current_schema()').fetchone()[0]
        snapshot=connection.execute('SELECT pg_export_snapshot()').fetchone()[0]
        rows=_rows(connection,schema,max_rows)
        with tempfile.TemporaryDirectory(dir=root,prefix='.backup-') as scratch:
            dump=Path(scratch)/'database.dump'
            _tool(['pg_dump','--format=custom','--no-owner','--no-privileges','--schema='+schema,'--snapshot='+snapshot,'--file='+str(dump)],connection.info.dsn)
            database=commit_artifact(dump,root,hashlib.sha256(dump.read_bytes()).hexdigest())
        pending=list(_discover(rows));objects=[];seen=set()
        while pending:
            manifest=pending.pop();key=(manifest['root'],manifest['sha256'])
            if key in seen:continue
            if len(seen)>=max_artifacts:raise ValueError('Backup artifact budget exceeded')
            seen.add(key)
            if not verify_artifact(manifest):raise IntegrityFailure('Referenced object unavailable during backup')
            path=artifact_path(manifest)
            # Small frozen JSON exhibits can carry references absent from SQL rows.
            if manifest['bytes']<=10*1024**2:
                with path.open('rb') as stream:first=stream.read(1)
                if first in (b'{',b'['):
                    try:pending.extend(_discover(json.loads(path.read_bytes())))
                    except (UnicodeError,json.JSONDecodeError):pass
            destination=root/'roots'/_root_key(manifest['root']);destination.mkdir(parents=True,exist_ok=True)
            copied=commit_artifact(path,destination,manifest['sha256'])
            objects.append({'logical':manifest,'backup':copied})
        hashes=_hashes(rows)
        scopes=sorted({canonical_id('backup_scope',m['scope']) for records in rows.values() for row in records for m in _scope_objects(row)})
        backup={'contract_version':1,'schema':schema,'source_database':_identity(connection.info.dsn),'database':database,
                'objects':sorted(objects,key=lambda o:(o['logical']['root'],o['logical']['sha256'])),
                'table_hashes':hashes,'scope_hashes':scopes,'max_rows':max_rows}
        backup['backup_id']=_seal(backup)
        return backup


def _scope_objects(value):
    if isinstance(value,dict):
        if isinstance(value.get('scope'),dict):yield value
        for child in value.values():yield from _scope_objects(child)
    elif isinstance(value,list):
        for child in value:yield from _scope_objects(child)


def _validate(backup):
    try:
        if backup['contract_version']!=1 or backup['backup_id']!=_seal(backup):raise ValueError('Seal mismatch')
        if not verify_artifact(backup['database']):raise ValueError('Dump unavailable')
        for obj in backup['objects']:
            ArtifactManifest.model_validate(obj['logical'])
            if not verify_artifact(obj['backup']) or obj['logical']['sha256']!=obj['backup']['sha256'] or obj['logical']['bytes']!=obj['backup']['bytes']:raise ValueError('Object unavailable')
    except (KeyError,TypeError,ValueError,OSError) as exc:raise IntegrityFailure('Backup manifest or referenced object failed integrity verification') from exc


@contextmanager
def restored_reads(backup_manifest,target):
    """Mount a verified copy for trusted restore tools without rewriting evidence."""
    mapping={o['logical']['root']:str(Path(target['artifact_root'])/'roots'/_root_key(o['logical']['root'])) for o in backup_manifest['objects']}
    with read_mounts(mapping):yield


def restore_inventory(backup_manifest,target):
    if target.get('isolated') is not True:raise ValueError('Explicit isolated target required')
    if _identity(target['database_url'])==backup_manifest['source_database']:raise ValueError('Cannot restore over source database')
    _validate(backup_manifest)
    root=Path(target['artifact_root']).resolve(strict=True)
    with psycopg.connect(target['database_url'],autocommit=True) as connection:
        if connection.execute("SELECT 1 FROM pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema') LIMIT 1").fetchone():raise ValueError('Restore database must be empty')
        for obj in backup_manifest['objects']:
            destination=root/'roots'/_root_key(obj['logical']['root']);destination.mkdir(parents=True,exist_ok=True)
            commit_artifact(artifact_path(obj['backup']),destination,obj['logical']['sha256'])
        dump=artifact_path(backup_manifest['database'])
        command=['pg_restore','--dbname='+conninfo_to_dict(target['database_url'])['dbname'],'--exit-on-error','--single-transaction','--no-owner','--no-privileges']
        if backup_manifest['schema']=='public':
            # Every new PostgreSQL database already owns its default public schema.
            # Omit that single CREATE SCHEMA TOC item rather than dropping anything.
            listing=_tool(['pg_restore','--list',str(dump)],target['database_url']).decode()
            lines=[line for line in listing.splitlines() if ' SCHEMA - public ' not in line]
            with tempfile.TemporaryDirectory(prefix='.restore-',dir=root) as scratch:
                toc=Path(scratch)/'restore.list';toc.write_text('\n'.join(lines)+'\n')
                _tool(command+['--use-list='+str(toc),str(dump)],target['database_url'])
        else:_tool(command+[str(dump)],target['database_url'])
        with connection.transaction():
            rows=_rows(connection,backup_manifest['schema'],backup_manifest['max_rows'])
        hashes=_hashes(rows)
        missing=[]
        with restored_reads(backup_manifest,target):
            for obj in backup_manifest['objects']:
                if not verify_artifact(obj['logical']):missing.append(obj['logical']['uri'])
        matches=hashes==backup_manifest['table_hashes']
        if not matches or missing:raise IntegrityFailure('Restored catalog or referenced evidence differs from backup')
        return {'state':'verified','backup_id':backup_manifest['backup_id'],'missing_referenced_artifacts':missing,
                'case_hashes_match':matches,'event_hashes_match':matches,'scope_hashes':backup_manifest['scope_hashes'],
                'table_hashes':hashes,'objects_verified':len(backup_manifest['objects']),
                'restored_snapshot_ids':sorted(r['snapshot_id'] for r in rows.get('snapshot',[])),
                'basis_id':target.get('acceptance_basis_id')}
