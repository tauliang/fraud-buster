"""Conservative staging-only collection with catalog holds and locked rechecks."""
import hashlib
import os
from pathlib import Path
from typing import Annotated,Literal
from urllib.parse import urlparse,unquote
from pydantic import Field,StrictInt
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.references.adapters import Strict,Hash,Text

# Completed catalog objects are retained indefinitely. No evidence deletion policy
# is implied by the seven-day failed-staging grace period.
# Nested supplemental artifact descriptors/hashes in review_case, review_event
# and frozen export_job JSON are scanned recursively by these existing holds.
REFERENCES=('artifact','dataset_revision','revision_observation','snapshot','snapshot_manifest',
 'snapshot_dependency','artifact_dependency','evidence_bundle','signal','snapshot_signal','rule_evaluation',
 'quality_result','capability_result','analysis_request','query_job','case_signal','review_case','review_event',
 'export_job','independent_round','independent_submission','independent_resolution','independent_command','independent_readiness_binding','status_context','relationship_snapshot','link_proposal','link_decision',
 'identity_view_version','link_invalidation','investigation_run','investigation_snapshot','investigation_dependency','case_cluster_pin','provider_dossier','case_provider_pin')


class Item(Strict):
    object_id:Hash
    uri:Text
    sha256:Hash
    bytes:Annotated[StrictInt,Field(ge=0,le=100*1024**2)]


class Inventory(Strict):
    contract_version:Literal[1]
    staging_root:Text
    grace_days:Annotated[StrictInt,Field(ge=1,le=365)]=7
    items:Annotated[list[Item],Field(max_length=10000)]


def _root(inventory):
    root=Path(inventory.staging_root)
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve()!=root:raise ValueError('Staging root must be an existing canonical private directory')
    if len({x.object_id for x in inventory.items})!=len(inventory.items):raise ValueError('Duplicate inventory identity')
    return root


def _name(root,item):
    uri=urlparse(item.uri)
    path=Path(unquote(uri.path))
    # Only direct staging children are supported; no traversals or object-store paths.
    if uri.scheme!='file' or uri.netloc or uri.query or uri.fragment or path.parent!=root or path.as_uri()!=item.uri:return None
    return path.name


def _matches(fd,item):
    import stat
    metadata=os.fstat(fd)
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_size!=item.bytes:return False
    digest=hashlib.sha256()
    while chunk:=os.read(fd,1024**2):digest.update(chunk)
    return digest.hexdigest()==item.sha256


def _eligible(cursor,item,grace_days):
    cursor.execute('''SELECT s.*,r.status FROM staging_object s JOIN pipeline_run r USING(run_id)
      WHERE object_id=%s AND deleted_at IS NULL AND created_at<=now()-(%s*interval '1 day')''',(item.object_id,grace_days))
    row=cursor.fetchone()
    if row is None or row['status'] not in {'failed','cancelled'} or (row['uri'],row['content_hash'],row['bytes'])!=(item.uri,item.sha256,item.bytes):return False
    cursor.execute('SELECT 1 FROM retention_hold WHERE content_hash=%s',(item.sha256,))
    if cursor.fetchone():return False
    values=Jsonb({'uri':item.uri,'hash':item.sha256})
    for table in REFERENCES:
        cursor.execute(sql.SQL("SELECT 1 FROM {} t WHERE jsonb_path_exists(to_jsonb(t),'$.** ? (@ == $uri || @ == $hash)',%s::jsonb) LIMIT 1").format(sql.Identifier(table)),(values,))
        if cursor.fetchone():return False
    return True


def garbage_collection_candidates(connection,inventory:dict[str,object])->list[str]:
    data=Inventory.model_validate(inventory);root=_root(data);candidates=[]
    directory=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            for item in data.items:
                name=_name(root,item)
                if name is None or not _eligible(cursor,item,data.grace_days):continue
                try:fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
                except OSError:continue
                try:
                    if _matches(fd,item):candidates.append(item.object_id)
                finally:os.close(fd)
    finally:os.close(directory)
    return sorted(candidates)


def delete_staging_candidate(connection,object_id:str,inventory:dict[str,object])->bool:
    """Operator-only deletion; never trust a previously computed candidate list."""
    data=Inventory.model_validate(inventory);root=_root(data)
    item=next((x for x in data.items if x.object_id==object_id),None)
    if item is None:return False
    name=_name(root,item)
    if name is None:return False
    directory=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
            tables=sorted(set(REFERENCES)|{'retention_hold','pipeline_run','staging_object'})
            # NOWAIT avoids lock cycles with concurrent publishers; operators retry.
            cursor.execute(sql.SQL('LOCK TABLE {} IN SHARE MODE NOWAIT').format(sql.SQL(',').join(map(sql.Identifier,tables))))
            if not _eligible(cursor,item,data.grace_days):return False
            try:fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
            except OSError:return False
            try:
                if not _matches(fd,item):return False
                before=os.fstat(fd);current=os.stat(name,dir_fd=directory,follow_symlinks=False)
                if (before.st_dev,before.st_ino)!=(current.st_dev,current.st_ino):return False
                os.unlink(name,dir_fd=directory);os.fsync(directory)
                cursor.execute('UPDATE staging_object SET deleted_at=now() WHERE object_id=%s',(object_id,))
                return True
            finally:os.close(fd)
    finally:os.close(directory)
