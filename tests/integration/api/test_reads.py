"""Scope, immutable paging, original catalog reads and safe public failures."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from copy import deepcopy
import pytest
from fastapi.testclient import TestClient
from fiscal_sentry.catalog.publication import publish_snapshot
from fiscal_sentry.api.app import create_app


def test_unauthorized_snapshot_and_changed_cursor(api_env):
    e=api_env; c=e['client']; snapshot=e['publication']['snapshot_id']
    page=c.get('/v1/signals',params={'snapshot':snapshot,'limit':1})
    assert page.status_code==200
    assert len(page.json()['items'])==1 and page.json()['next_cursor']
    cursor=page.json()['next_cursor']
    assert c.get('/v1/signals',params={'snapshot':snapshot,'limit':1,'rule':'R002','cursor':cursor}).status_code==400
    c.headers['Authorization']='Bearer '+e['token'](data_scopes=[])
    assert c.get('/v1/signals',params={'snapshot':snapshot}).status_code==403


@pytest.mark.parametrize('change',[{'aud':'other'},{'iss':'https://other.test'},
    {'exp':datetime.now(timezone.utc)-timedelta(minutes=1)},{'roles':['administrator'],'data_scopes':[]},
    {'sub':''},{'exp':None},{'roles':'analyst'}])
def test_invalid_or_missing_input(api_env,change):
    c=api_env['client']; c.headers['Authorization']='Bearer '+api_env['token'](**change)
    response=c.get('/v1/signals',params={'snapshot':api_env['publication']['snapshot_id']})
    assert response.status_code in (401,403)
    assert response.json()['request_id'] and response.json()['code']


@pytest.mark.parametrize('params',[{}, {'snapshot':'bad'},{'snapshot':'a'*64,'limit':0},
    {'snapshot':'a'*64,'limit':101},{'snapshot':'a'*64,'cursor':'malformed'}])
def test_read_parameters_are_bounded(api_env,params):
    assert api_env['client'].get('/v1/signals',params=params).status_code==400


def test_scope_and_provenance(api_env):
    e=api_env; c=e['client']; snapshot=e['publication']['snapshot_id']
    page=c.get('/v1/signals',params={'snapshot':snapshot}).json()
    lead=page['items'][0]
    assert page['snapshot_id']==snapshot and page['contract_version']==1
    assert lead['subject']['role']=='billing' and lead['subject']['program']=='Medicaid'
    detail=c.get('/v1/signals/'+lead['signal_id']).json()
    assert detail['evidence_status']=='available' and detail['evidence']['bundle_id']
    assert '/private/' not in str(detail) and 'file://' not in str(detail)
    quality=c.get('/v1/snapshots/'+snapshot+'/quality').json()
    assert quality['capability']['status']=='available'
    c.headers['Authorization']='Bearer '+e['token'](data_scopes=[e['scope']|{'program':'Medicare'}])
    assert c.get('/v1/signals/'+lead['signal_id']).status_code==403
    assert c.get('/v1/snapshots/'+snapshot+'/quality').status_code==403
    assert c.get('/v1/analysis-runs/'+e['publication']['run_id']).status_code==403


def test_paging_stays_pinned_across_activation(api_env):
    e=api_env;c=e['client']; snapshot=e['publication']['snapshot_id']
    page=c.get('/v1/signals',params={'snapshot':snapshot,'limit':1}).json()
    publish_snapshot(e['db'],e['clean'],'pilot',1)
    following=c.get('/v1/signals',params={'snapshot':snapshot,'limit':1,'cursor':page['next_cursor']}).json()
    assert following['snapshot_id']==snapshot
    assert following['items'][0]['signal_id']!=page['items'][0]['signal_id']
    assert following['next_cursor'] is None
    assert c.get('/v1/signals',params={'snapshot':e['clean']['snapshot_id']}).json()['items']==[]
    corrupt=page['next_cursor'][:-3]+'abc'
    assert c.get('/v1/signals',params={'snapshot':snapshot,'cursor':corrupt}).status_code==400
    assert c.get('/v1/signals',params={'snapshot':e['clean']['snapshot_id'],'cursor':page['next_cursor']}).status_code==400


def test_provider_missingness_and_dataset_reads(api_env):
    e=api_env;c=e['client']; snapshot=e['publication']['snapshot_id']
    r=c.get('/v1/providers/1234567893/history',params={'snapshot':snapshot,'role':'billing',
        'dataset':'hcpcs','start_month':'2017-12','end_month':'2018-02'})
    assert r.status_code==200
    rows=r.json()['items']
    assert rows[0]['released_lines'] is None and rows[0]['status']=='unknown'
    assert rows[1]['released_lines']==20 and rows[2]['released_lines']==22
    assert rows[1]['amount'] is None and rows[1]['amount_status']=='unqualified'
    datasets=c.get('/v1/datasets').json()
    assert datasets['items'][0]['dataset_id']=='medicaid-provider-spending'
    assert datasets['items'][0]['integrity_state']=='verified'
    assert 'file://' not in str(datasets)
    assert c.get('/v1/datasets',params={'dataset':'revoked'}).status_code==403
    assert c.get('/v1/providers/1234567893/history',params={'snapshot':snapshot,'role':'provider',
        'dataset':'hcpcs','start_month':'2018-01','end_month':'2018-02'}).status_code==403
    assert c.get('/v1/providers/1234567893/history',params={'snapshot':snapshot,'role':'billing',
        'dataset':'hcpcs','start_month':'2018-02','end_month':'2018-01'}).status_code==400


def test_safe_error_envelope_and_no_body_identity(api_env):
    c=api_env['client']; del c.headers['Authorization']
    assert c.get('/v1/datasets').status_code==401
    c.headers['Authorization']='Bearer invalid'
    assert c.get('/v1/datasets').status_code==401
    c.headers['Authorization']='Bearer '+api_env['token']()
    r=c.get('/v1/signals/'+'f'*64)
    assert r.status_code==404 and r.json()['retryable'] is False
    assert r.headers['X-Request-ID']==r.json()['request_id']


def test_local_identity_is_loopback_only(api_env):
    settings=api_env['settings']|{'auth_mode':'local','bind':'0.0.0.0'}
    with pytest.raises(ValueError): create_app(settings,api_env['services'])
    services=api_env['services']|{'development_principal':{'sub':'local-analyst','roles':['analyst'],
        'data_scopes':[{k:api_env['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}}
    app=create_app(settings|{'bind':'127.0.0.1'},services)
    assert TestClient(app,client=('127.0.0.1',1234)).get('/v1/datasets').status_code==200
    assert TestClient(app,client=('203.0.113.7',1234)).get('/v1/datasets').status_code==401


def test_bad_signature_and_non_rsa_tokens_are_rejected(api_env):
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    e=api_env;c=e['client']; original=e['token']()
    claims=jwt.decode(original,options={'verify_signature':False})
    for encoded in (jwt.encode(claims,rsa.generate_private_key(public_exponent=65537,key_size=2048),algorithm='RS256'),
                    jwt.encode(claims,'untrusted-hmac-key-32-bytes-long!!',algorithm='HS256')):
        c.headers['Authorization']='Bearer '+encoded
        assert c.get('/v1/datasets').status_code==401


def test_dependency_failure_is_safe(api_env):
    import psycopg
    from fiscal_sentry.api.catalog import CatalogReads
    extra=psycopg.connect(api_env['db'].info.dsn)
    services=api_env['services']|{'catalog':CatalogReads(extra),'connection_factory':lambda:extra}
    c=TestClient(create_app(api_env['settings'],services))
    c.headers['Authorization']='Bearer '+api_env['token']()
    extra.close()
    r=c.get('/v1/datasets')
    assert r.status_code==503 and r.json()['retryable'] is True
    assert 'SELECT' not in str(r.json()) and 'postgres' not in str(r.json())


def test_missing_evidence_is_visible(api_env):
    from fiscal_sentry.features.monthly import artifact_path
    e=api_env;c=e['client']; signal=e['publication']['bundles'][0]
    path=artifact_path(signal['files'][0]['artifact']); original=path.read_bytes()
    try:
        path.unlink()
        r=c.get('/v1/signals/'+signal['signal_id'])
        assert r.status_code==409 and r.json()['code']=='integrity_failure'
    finally: path.write_bytes(original)


def test_monthly_history_retains_cohort_and_coverage(api_env):
    e=api_env;r=e['client'].get('/v1/providers/1234567893/history',params={'snapshot':e['publication']['snapshot_id'],
        'role':'billing','dataset':'hcpcs','start_month':'2018-01','end_month':'2018-02'})
    assert r.json()['scope']['cohort']=='fictional' and r.json()['scope']['program']=='Medicaid'
    assert r.json()['coverage']['denominator']=='original_source_rows'


@pytest.mark.parametrize('scope_change',[{'program':'Medicare'},{'provider_role':'servicing'},{'cohort':'other'}])
def test_dataset_revision_metadata_is_scoped(api_env,scope_change):
    e=api_env;c=e['client'];scope={k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}
    c.headers['Authorization']='Bearer '+e['token'](data_scopes=[scope|scope_change])
    response=c.get('/v1/datasets')
    assert response.status_code==200 and response.json()['items']==[]
    assert c.get('/v1/datasets',params={'dataset':'hcpcs'}).status_code==403


def test_default_connection_cannot_lose_acknowledged_http_submission(api_env):
    import psycopg
    from psycopg import sql
    from fiscal_sentry.api.catalog import CatalogReads
    e=api_env;db=e['db'];schema=db.execute('SELECT current_schema()').fetchone()[0]
    with psycopg.connect(db.info.dsn) as owned:
        owned.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)));owned.commit()
        services=e['services']|{'catalog':CatalogReads(owned),'connection':owned}
        app=create_app(e['settings'],services)
        with TestClient(app) as client:
            client.headers['Authorization']='Bearer '+e['token'](roles=['administrator'])
            assert client.get('/v1/datasets').status_code==200
            rule=e['publication']['context']['batch_context']['rule']
            body={'revision_ids':e['scope']['revision_ids'],'reference_ids':[],'cohort':'fictional',
                'rules':[{'rule_id':'R001','rule_hash':rule['rule_hash'],'config_hash':rule['config_hash']}]}
            response=client.post('/v1/analysis-runs',json=body,headers={'Idempotency-Key':'http-owned-transaction'})
            assert response.status_code==202
            identity=response.json()['request_id']
            assert db.execute('SELECT count(*) FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()[0]==1
            owned.rollback()
            assert db.execute('SELECT count(*) FROM analysis_request WHERE request_id=%s',(identity,)).fetchone()[0]==1


def test_history_rejects_oversized_input_before_hashing(api_env,monkeypatch):
    from fiscal_sentry.api import catalog
    from fiscal_sentry.contracts.errors import FiscalSentryError
    e=api_env;service=e['services']['catalog']; original=service.snapshot
    def oversized(identity,actor):
        payload=deepcopy(original(identity,actor))
        payload['context']['feature_manifest']['outputs'][0]['bytes']=100*1024**2+1
        return payload
    monkeypatch.setattr(service,'snapshot',oversized)
    # The artifact verifier performs IO. Only the snapshot record is varied.
    # Oversized input must reach a named capacity outcome before hashing bytes.
    r=e['client'].get('/v1/providers/1234567893/history',params={'snapshot':e['publication']['snapshot_id'],
        'role':'billing','dataset':'hcpcs','start_month':'2018-01','end_month':'2018-02'})
    assert r.status_code==429 and r.json()['code']=='capacity_exceeded'


def test_concurrent_http_retries_commit_before_response(api_env):
    import asyncio
    import httpx
    e=api_env;rule=e['publication']['context']['batch_context']['rule']
    body={'revision_ids':e['scope']['revision_ids'],'reference_ids':[],'cohort':'fictional',
        'rules':[{'rule_id':'R001','rule_hash':rule['rule_hash'],'config_hash':rule['config_hash']}]}
    async def submit():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=e['app']),base_url='http://testserver',
            headers={'Authorization':'Bearer '+e['token'](roles=['administrator']),'Idempotency-Key':'http-race'}) as client:
            responses=await asyncio.gather(client.post('/v1/analysis-runs',json=body),client.post('/v1/analysis-runs',json=body))
            assert [r.status_code for r in responses]==[202,202]
            assert responses[0].json()==responses[1].json()
    asyncio.run(submit())
    assert e['db'].execute('SELECT count(*) FROM analysis_request').fetchone()[0]==1
    assert e['db'].execute('SELECT count(*) FROM request_outbox').fetchone()[0]==1


def test_history_output_capacity_does_not_invent_missing_months(api_env):
    e=api_env;e['settings']['query_row_limit']=1
    r=e['client'].get('/v1/providers/1234567893/history',params={'snapshot':e['publication']['snapshot_id'],
        'role':'billing','dataset':'hcpcs','start_month':'2018-01','end_month':'2018-02'})
    assert r.status_code==429 and r.json()['code']=='capacity_exceeded'
    assert 'items' not in r.json()
