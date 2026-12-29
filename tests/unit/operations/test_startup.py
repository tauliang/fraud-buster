from pathlib import Path
import pytest
from fraud_buster.operations.startup import load_settings,make_app

def environment(tmp_path):
    roots={name:tmp_path/name for name in ('raw','build','artifacts')}
    for p in roots.values():p.mkdir()
    secret=tmp_path/'cursor';secret.write_bytes(b'x'*32)
    return {'HHS_DATA_ROOT':str(roots['raw']),'FRAUD_BUSTER_BUILD_ROOT':str(roots['build']),
        'FRAUD_BUSTER_ARTIFACT_ROOT':str(roots['artifacts']),'DATABASE_URL':'postgresql://postgres@localhost/test',
        'FRAUD_BUSTER_AUTH_MODE':'oidc','FRAUD_BUSTER_BIND':'0.0.0.0','FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT':'64MiB','FRAUD_BUSTER_SPILL_LIMIT':'1MiB',
        'FRAUD_BUSTER_OIDC_ISSUER':'https://example.test','FRAUD_BUSTER_OIDC_AUDIENCE':'fraud_buster','FRAUD_BUSTER_OIDC_JWKS_URL':'https://example.test/keys',
        'FRAUD_BUSTER_CURSOR_SECRET_FILE':str(secret),'PATH':'irrelevant'}

def test_shared_startup_rejects_local_identity(tmp_path):
    with pytest.raises(ValueError):load_settings(environment(tmp_path)|{'FRAUD_BUSTER_AUTH_MODE':'local'})

def test_secret_and_roots_are_validated_before_connecting(tmp_path):
    env=environment(tmp_path);settings,secret=load_settings(env)
    assert settings['auth_mode']=='oidc' and len(secret)==32
    Path(env['FRAUD_BUSTER_CURSOR_SECRET_FILE']).write_bytes(b'short')
    with pytest.raises(ValueError):load_settings(env)

def test_liveness_does_not_connect_and_readiness_fails_visibly(tmp_path):
    from fastapi.testclient import TestClient
    import psycopg
    def unavailable():raise psycopg.OperationalError('private detail')
    settings,secret=load_settings(environment(tmp_path))
    app=make_app(settings,secret,unavailable)
    client=TestClient(app)
    assert client.get('/health/live').status_code==200
    response=client.get('/health/ready')
    assert response.status_code==503 and 'private detail' not in response.text


def test_optional_person_authority_file_survives_strict_environment_filter(tmp_path):
    import json
    from fraud_buster.api.app import create_app
    from fraud_buster.api.catalog import CatalogReads
    env=environment(tmp_path);registry=tmp_path/'operator-people.json'
    registry.write_text(json.dumps(dict(contract_version=1,bindings=[])))
    settings,secret=load_settings(env|{'FRAUD_BUSTER_PERSON_AUTHORITY_FILE':str(registry)})
    assert settings['person_authority_file']==str(registry)
    app=create_app(settings,dict(catalog=CatalogReads(None),cursor_secret=secret,connection_factory=lambda:None))
    assert app.state.settings['person_authority'].resolve(settings['oidc_issuer'],'demonstrator') is None
    registry.write_text('invalid')
    with pytest.raises(ValueError):create_app(settings,dict(catalog=CatalogReads(None),cursor_secret=secret))


def test_optional_secret_file_and_invalid_host_attestation_fail_before_connect(tmp_path):
    env=environment(tmp_path);database=tmp_path/'database-secret';database.write_text(env['DATABASE_URL'])
    settings,_=load_settings(env|{'DATABASE_URL_FILE':str(database)})
    assert settings['database_url'].get_secret_value()==env['DATABASE_URL']
    with pytest.raises(ValueError):load_settings(env|{'FRAUD_BUSTER_LOCAL_DEMO':'true'})
    with pytest.raises(ValueError):load_settings(env|{'FRAUD_BUSTER_HOST_ROOTS_JSON':'{}'})


def test_shared_application_readiness_connects_lazily(tmp_path,monkeypatch):
    from contextlib import contextmanager
    from fastapi.testclient import TestClient
    import fraud_buster.operations.startup as module
    env=environment(tmp_path)
    for key,value in env.items():monkeypatch.setenv(key,value)
    calls=[]
    class Connection:
        def execute(self,sql):calls.append(sql)
    @contextmanager
    def connect(dsn,autocommit):
        assert dsn==env['DATABASE_URL'] and autocommit
        yield Connection()
    monkeypatch.setattr(module.psycopg,'connect',connect)
    app=module.application();assert not calls
    assert TestClient(app).get('/health/ready').status_code==200 and calls
