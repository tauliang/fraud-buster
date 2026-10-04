from pathlib import Path
import pytest
from fraud_scout.operations.startup import load_settings,make_app

def environment(tmp_path):
    roots={name:tmp_path/name for name in ('raw','build','artifacts')}
    for p in roots.values():p.mkdir()
    secret=tmp_path/'cursor';secret.write_bytes(b'x'*32)
    return {'HHS_DATA_ROOT':str(roots['raw']),'FRAUD_SCOUT_BUILD_ROOT':str(roots['build']),
        'FRAUD_SCOUT_ARTIFACT_ROOT':str(roots['artifacts']),'DATABASE_URL':'postgresql://postgres@localhost/test',
        'FRAUD_SCOUT_AUTH_MODE':'oidc','FRAUD_SCOUT_BIND':'0.0.0.0','FRAUD_SCOUT_ANALYTICS_MEMORY_LIMIT':'64MiB','FRAUD_SCOUT_SPILL_LIMIT':'1MiB',
        'FRAUD_SCOUT_OIDC_ISSUER':'https://example.test','FRAUD_SCOUT_OIDC_AUDIENCE':'fraud_scout','FRAUD_SCOUT_OIDC_JWKS_URL':'https://example.test/keys',
        'FRAUD_SCOUT_CURSOR_SECRET_FILE':str(secret),'PATH':'irrelevant'}

def test_shared_startup_rejects_local_identity(tmp_path):
    with pytest.raises(ValueError):load_settings(environment(tmp_path)|{'FRAUD_SCOUT_AUTH_MODE':'local'})

def test_secret_and_roots_are_validated_before_connecting(tmp_path):
    env=environment(tmp_path);settings,secret=load_settings(env)
    assert settings['auth_mode']=='oidc' and len(secret)==32
    Path(env['FRAUD_SCOUT_CURSOR_SECRET_FILE']).write_bytes(b'short')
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
