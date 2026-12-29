"""Frozen HTML and concealed first-pass evidence are conservative GC holds."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
import hashlib
from pathlib import Path
from uuid import uuid4
import pytest
from provider_fixture import provider_input
from test_independent import trusted
from fraud_buster.cases.exports import request_export
from fraud_buster.cases.export_worker import run_export
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.storage.mounts import artifact_path
from fraud_buster.storage.retention import garbage_collection_candidates,delete_staging_candidate


def staging(db,root,content):
    root.mkdir();path=root/'unpublished.pending';path.write_bytes(content);digest=hashlib.sha256(content).hexdigest();run=str(uuid4());identity=canonical_id('staging_object',dict(uri=path.as_uri(),hash=digest))
    db.execute("INSERT INTO pipeline_run(run_id,fingerprint,attempt,resolved_inputs,stage,status) VALUES (%s,%s,1,'{}','failed','failed')",(run,canonical_id('fixture_run',dict(run=run))))
    db.execute('INSERT INTO staging_object(object_id,run_id,uri,content_hash,bytes,created_at) VALUES (%s,%s,%s,%s,%s,%s)',(identity,run,path.as_uri(),digest,len(content),datetime.now(timezone.utc)-timedelta(days=8)))
    return dict(contract_version=1,staging_root=str(root),grace_days=7,items=[dict(object_id=identity,uri=path.as_uri(),sha256=digest,bytes=len(content))])


def test_concealed_submission_holds_hash_absent_from_public_projections(trusted,provider_input,tmp_path):
    from test_independent import start,submit
    from test_provider_assessments import reviewing
    e,s,_=trusted;inventory=staging(e['db'],tmp_path/'staging',b'Unique private decision evidence digest');item=inventory['items'][0]
    c=reviewing(e,provider_input);r=start(e,s,c)
    assert garbage_collection_candidates(e['db'],inventory)==[item['object_id']]
    submit(e,s,c,r,'r1',rationale=item['sha256'])
    for table in ['review_case','review_event','export_job']:
        assert not e['db'].execute('SELECT 1 FROM '+table+' WHERE to_jsonb('+table+')::text LIKE %s',('%'+item['sha256']+'%',)).fetchone()
    assert garbage_collection_candidates(e['db'],inventory)==[]
    assert not delete_staging_candidate(e['db'],item['object_id'],inventory)
    assert (tmp_path/'staging'/'unpublished.pending').is_file()


def test_summary_descriptor_column_retains_duplicate_staging_bytes(api_env,tmp_path):
    from test_commands import actor,new_case
    e=api_env;c=new_case(e);j=request_export(e['db'],c['case_id'],actor(e),1);run_export(e['db'],j['job_id'],Path(e['settings']['artifact_root']))
    artifact=e['db'].execute('SELECT summary_artifact FROM export_job WHERE job_id=%s',(j['job_id'],)).fetchone()[0]
    inventory=staging(e['db'],tmp_path/'html-staging',artifact_path(artifact).read_bytes());item=inventory['items'][0]
    assert item['sha256']==artifact['sha256']
    assert garbage_collection_candidates(e['db'],inventory)==[]
    assert not delete_staging_candidate(e['db'],item['object_id'],inventory)


def test_staging_inventory_and_disappeared_objects_fail_closed(db,tmp_path):
    inventory=staging(db,tmp_path/'staging',b'Absent staging bytes');item=inventory['items'][0]
    with pytest.raises(ValueError):garbage_collection_candidates(db,inventory|dict(staging_root='relative'))
    with pytest.raises(ValueError):garbage_collection_candidates(db,inventory|dict(items=[item,item]))
    assert not delete_staging_candidate(db,'f'*64,inventory)
    outside=deepcopy(inventory);outside['items'][0]['uri']=(tmp_path/'outside.pending').as_uri()
    assert not delete_staging_candidate(db,item['object_id'],outside)
    Path(item['uri'].removeprefix('file://')).unlink()
    assert garbage_collection_candidates(db,inventory)==[]
    assert not delete_staging_candidate(db,item['object_id'],inventory)
