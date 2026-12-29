import importlib
from datetime import datetime,timedelta,timezone
import jwt
from fastapi.testclient import TestClient
from api_fixture import api_env,api_publication,api_clean,signing_key


def test_local_personas_and_claim_tampering(api_env,signing_key):
    local=importlib.import_module('fraud_buster.operations.local')
    app=local.make_local_app(api_env['settings']|{'local_demo':True,'seed_demo':True},b'x'*32,api_env['services'],private_key=signing_key)
    client=TestClient(app,base_url="http://127.0.0.1")
    assert client.get('/v1/demo/config').json()['enabled'] is True
    for persona,role in [('analyst','analyst'),('reviewer','reviewer')]:
        response=client.post('/v1/demo/session',json={'persona':persona});assert response.status_code==200,response.text
        token=response.json()['access_token']
        verified=client.get('/v1/session',headers={'Authorization':'Bearer '+token})
        assert verified.status_code==200
        assert verified.json()['principal']['roles']==[role]
        assert verified.json()['principal']['sub']=='demo-'+persona
        parts=token.split('.');parts[1]=parts[1][:-2]+'AA'
        assert client.get('/v1/session',headers={'Authorization':'Bearer '+'.'.join(parts)}).status_code==401
    for body in ({'persona':'administrator'},{'persona':'analyst','roles':['administrator']},{'persona':'analyst','data_scopes':[]}):
        assert client.post('/v1/demo/session',json=body).status_code==400
    assert client.get('/v1/session').status_code==401
    expired=api_env['token'](exp=datetime.now(timezone.utc)-timedelta(seconds=1))
    assert client.get('/v1/session',headers={'Authorization':'Bearer '+expired}).status_code==401
    assert api_env['client'].post('/v1/demo/session',json={'persona':'analyst'}).status_code==404


def test_local_factory_refuses_shared_settings(api_env,signing_key):
    import pytest
    local=importlib.import_module('fraud_buster.operations.local')
    with pytest.raises(ValueError):local.make_local_app(api_env['settings'],b'x'*32,api_env['services'],private_key=signing_key)


def test_seeded_starting_points_are_visible_without_filesystem_details(db,tmp_path,signing_key):
    from fraud_buster.operations.demo_seed import seed_local_demo
    from fraud_buster.api.catalog import CatalogReads
    from fraud_buster.operations.local import make_local_app
    from contextlib import contextmanager
    roots={key:tmp_path/key for key in ('raw_root','build_root','artifact_root')}
    for path in roots.values():path.mkdir()
    receipt=seed_local_demo(db,roots|{'seed_demo':True})
    @contextmanager
    def connect():yield db
    settings=roots|{'local_demo':True,'auth_mode':'oidc','bind':'0.0.0.0','oidc_issuer':'https://local.example.test','oidc_audience':'local','oidc_jwks_url':'https://local.example.test/keys'}
    client=TestClient(make_local_app(settings,b'x'*32,{'catalog':CatalogReads(db),'connection':db},private_key=signing_key),base_url="http://127.0.0.1")
    response=client.get('/v1/demo/config')
    assert response.json()['starting_points']['proposal_id']==receipt['link']['proposal_id']
    assert str(tmp_path) not in response.text and 'file:' not in response.text


def test_local_signin_refuses_untrusted_host_headers(api_env,signing_key):
    from fraud_buster.operations.local import make_local_app
    client=TestClient(make_local_app(api_env['settings']|{'local_demo':True},b'x'*32,api_env['services'],private_key=signing_key),base_url="http://127.0.0.1")
    response=client.post('/v1/demo/session',headers={'Host':'attacker.example'},json={'persona':'reviewer'})
    assert response.status_code==400 and 'access_token' not in response.text


def test_real_environment_factory_checks_worker_and_migration_receipts(db,tmp_path,monkeypatch):
    import hashlib
    from pathlib import Path
    from urllib.parse import quote
    from tests.unit.operations.test_local_startup import env
    from fraud_buster.operations.local import create_local_application,worker_health
    from fraud_buster.operations.demo_seed import seed_local_demo
    import pytest
    values=env(tmp_path)
    schema=db.execute('SELECT current_schema()').fetchone()[0]
    values.update(DATABASE_URL=f'postgresql://{quote(db.info.user)}@localhost:{db.info.port}/{quote(db.info.dbname)}?host='+quote(db.info.host,safe='')+'&options='+quote('-csearch_path='+schema,safe=''),
        FRAUD_BUSTER_MIGRATIONS_ROOT=str(Path('migrations').resolve()),FRAUD_BUSTER_SEED_DEMO='false',FRAUD_BUSTER_EXTERNAL_RAW='true')
    for name,value in values.items():monkeypatch.setenv(name,value)
    db.execute('CREATE TABLE local_migration(name text PRIMARY KEY,sha256 text)')
    for migration in sorted(Path('migrations').glob('*.sql')):
        db.execute('INSERT INTO local_migration VALUES(%s,%s)',(migration.name,hashlib.sha256(migration.read_bytes()).hexdigest()))
    seed_local_demo(db,{'seed_demo':False,'external_raw':True})
    client=TestClient(create_local_application(),base_url='http://127.0.0.1')
    assert client.get('/health/ready').status_code==503
    with pytest.raises(ValueError):worker_health()
    db.execute("INSERT INTO local_worker_heartbeat VALUES('query-export',now())")
    worker_health();assert client.get('/health/ready').status_code==200
    token=client.post('/v1/demo/session',json={'persona':'analyst'}).json()['access_token']
    assert client.get('/v1/session',headers={'Authorization':'Bearer '+token}).status_code==200
    assert client.get('/v1/demo/config').json()['starting_points'] is None
    db.execute("UPDATE local_migration SET sha256=repeat('0',64) WHERE name='001_catalog.sql'")
    assert client.get('/health/ready').status_code==503


def test_unseeded_readiness_checks_external_directory_and_recovers(db,tmp_path,signing_key):
    from fraud_buster.operations.demo_seed import seed_local_demo
    from fraud_buster.api.catalog import CatalogReads
    from fraud_buster.operations.local import make_local_app
    raw=tmp_path/'raw';raw.mkdir();source=raw/'source';source.write_bytes(b'unchanged')
    cfg={'local_demo':True,'external_raw':True,'seed_demo':False,'raw_root':raw,
         'auth_mode':'oidc','bind':'0.0.0.0','oidc_issuer':'https://local.example.test',
         'oidc_audience':'local','oidc_jwks_url':'https://local.example.test/keys'}
    seed_local_demo(db,cfg)
    client=TestClient(make_local_app(cfg,b'x'*32,{'catalog':CatalogReads(db),'connection':db},private_key=signing_key),base_url='http://127.0.0.1')
    assert client.get('/health/ready').status_code==200
    raw.chmod(0)
    try:
        response=client.get('/health/ready')
        assert response.status_code==503
        assert str(raw) not in response.text
    finally:raw.chmod(0o700)
    assert client.get('/health/ready').status_code==200
    assert source.read_bytes()==b'unchanged'
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0


def test_real_personas_have_only_the_real_count_cohort(api_env,signing_key):
    from fraud_buster.operations.local import make_local_app
    settings=api_env['settings']|{'local_demo':True,'real_demo':True,'seed_demo':False,'demo_cohort':'hhs-demo-2024-12'}
    client=TestClient(make_local_app(settings,b'x'*32,api_env['services'],private_key=signing_key),base_url='http://127.0.0.1')
    config=client.get('/v1/demo/config').json()
    assert config['fictional'] is False
    token=client.post('/v1/demo/session',json={'persona':'analyst'}).json()['access_token']
    claims=jwt.decode(token,signing_key.public_key(),algorithms=['RS256'],audience=settings['oidc_audience'])
    assert claims['data_scopes']==[{'dataset':'hcpcs','program':'Medicaid','provider_role':role,'cohort':'hhs-demo-2024-12'} for role in ('billing','servicing')]
