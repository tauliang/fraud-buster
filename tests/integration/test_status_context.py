"""Real PostgreSQL publication and HTTP authorization for R002 context."""
from datetime import datetime,timezone
import json,hashlib
from pathlib import Path
from copy import deepcopy
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from api_fixture import api_env,api_publication,api_clean,signing_key
from fiscal_sentry.references.publication import publish_status_context
from fiscal_sentry.references.adapters import resolve_policy
from fiscal_sentry.detection.registry import resolve_rule
from fiscal_sentry.catalog.revisions import register_revision
from fiscal_sentry.storage.artifacts import commit_artifact
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.features.monthly import artifact_path


def reference(env,tmp_path,effective='2018-09-15'):
    root=tmp_path/'references';root.mkdir(exist_ok=True)
    adapter=json.loads(Path('config/adapters/revoked.v1.json').read_text())
    logical={'npi':'1234567893','reason':'Synthetic revocation','enrollment_id':'fictional',
       'raw_effective_date':__import__('datetime').date.fromisoformat(effective),'raw_bar_expiration':__import__('datetime').date(2026,12,31)}
    schema=pa.schema([(name,pa.date32() if item['type']=='date32[day]' else pa.string()) for name,item in adapter['required_columns'].items()])
    row={name:logical.get(item['logical'],'Fictional') for name,item in adapter['required_columns'].items()}
    path=tmp_path/'reference.parquet';pq.write_table(pa.Table.from_pylist([row],schema=schema),path)
    raw=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest());adapter['pinned_artifact_sha256']=raw['sha256']
    dates={'observed':'2026-03-02'}
    revision=register_revision(env['db'],{'dataset_id':adapter['dataset_id'],'artifact_hash':raw['sha256'],'artifact_uri':raw['uri'],
      'observed_bytes':raw['bytes'],'expected_bytes':raw['bytes'],'format':'parquet','release_label':'fictional',
      'schema_hash':'a'*64,'schema_version':'1','mapping_version':'1','manifest_uri':raw['uri'],'integrity_state':'verified',
      'source_dates':dates,'observed_at':datetime.now(timezone.utc),'scope':{'program':'Medicare','role':'provider','cohort':'fictional'}})
    return {'revision_id':revision['revision_id'],'artifact':raw,'adapter':adapter,'metadata':dates|{'cohort':'fictional'}}


def publish(env,tmp_path,source):
    scope=env['scope'];subject={k:v for k,v in scope.items() if k!='provider_role'}|{'role':scope['provider_role'],'npi':'1234567893','state':None}
    policy=json.loads(Path('config/status-mappings/synthetic.v1.json').read_text())
    rule=resolve_rule('R002',{'implementation_commit':'d'*40,'reference_policy_hash':resolve_policy(policy)[1],
       'categories':['contemporaneous_action','boundary_ambiguity'],'selection_reviewer':'fictional','selection_evidence':'fixture'})
    return publish_status_context(env['db'],env['publication']['snapshot_id'],subject,'2018-09',[source],policy,rule,tmp_path/'references')


def test_status_context_retries_scopes_and_failed_evidence(api_env,tmp_path):
    env=api_env;source=reference(env,tmp_path);first=publish(env,tmp_path,source)
    assert publish(env,tmp_path,source)==first
    assert env['db'].execute('SELECT count(*) FROM status_context').fetchone()[0]==1
    snapshot=env['publication']['snapshot_id'];client=env['client']
    assert client.get('/v1/status-context/'+first['exhibit_id']).status_code==403
    restricted=client.get(f'/v1/snapshots/{snapshot}/status-context').json()
    assert restricted['qualification_status']=='restricted' and restricted['items']==[]
    scopes=[{k:env['scope'][k] for k in ('dataset','program','provider_role','cohort')},
      {'dataset':'revoked','program':'Medicare','provider_role':'provider','cohort':'fictional'}]
    client.headers['Authorization']='Bearer '+env['token'](data_scopes=scopes)
    response=client.get('/v1/status-context/'+first['exhibit_id']);assert response.status_code==200,response.text
    body=response.json();assert body['evaluation']['candidate']['categories']==['contemporaneous_action','boundary_ambiguity']
    assert body['activity']=={'released_lines':150,'allocation_status':'unallocated_across_reference_dates'}
    assert body['reference_scopes'][0]['program']=='Medicare'
    assert body['exhibits'][0]['source_dates']['observed']=='2026-03-02'
    assert body['scope']['program']=='Medicaid' and 'root' not in response.text and 'file:' not in response.text
    assert client.get(f'/v1/snapshots/{snapshot}/status-context?limit=0').status_code==400
    assert client.get(f'/v1/snapshots/{snapshot}/status-context?subject=bad').status_code==400
    assert client.get(f'/v1/snapshots/{snapshot}/status-context?subject=1234567893').json()['items'][0]['exhibit_id']==first['exhibit_id']
    newer=publish(env,tmp_path,reference(env,tmp_path,effective='2026-01-01'))
    assert newer['exhibit_id']!=first['exhibit_id']
    assert client.get('/v1/status-context/'+newer['exhibit_id']).json()['evaluation']['candidate'] is None
    pinned=client.get('/v1/status-context/'+first['exhibit_id']).json()
    assert {k:v for k,v in pinned.items() if k!='request_id'}=={k:v for k,v in body.items() if k!='request_id'}
    path=artifact_path(source['artifact']);path.chmod(0o644);path.write_bytes(b'bad')
    failed=client.get('/v1/status-context/'+first['exhibit_id']);assert failed.status_code==409
    assert client.get(f'/v1/snapshots/{snapshot}/status-context').status_code==409


def test_pinned_activity_evidence_must_remain_available(api_env,tmp_path):
    env=api_env;first=publish(env,tmp_path,reference(env,tmp_path))
    scopes=[{k:env['scope'][k] for k in ('dataset','program','provider_role','cohort')},
      {'dataset':'revoked','program':'Medicare','provider_role':'provider','cohort':'fictional'}]
    env['client'].headers['Authorization']='Bearer '+env['token'](data_scopes=scopes)
    output=next(item for item in env['publication']['context']['feature_manifest']['outputs'] if item['schema_version']=='hcpcs-monthly-v1')
    path=artifact_path(output);original=path.read_bytes()
    try:
        path.chmod(0o644);path.write_bytes(b'corrupt activity')
        assert env['client'].get('/v1/status-context/'+first['exhibit_id']).status_code==409
    finally:
        path.write_bytes(original);path.chmod(0o444)
