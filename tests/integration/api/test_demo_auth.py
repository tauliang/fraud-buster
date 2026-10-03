import importlib
from datetime import datetime,timedelta,timezone
import jwt
from fastapi.testclient import TestClient
from api_fixture import api_env,api_publication,api_clean,signing_key


def test_local_personas_and_claim_tampering(api_env,signing_key):
    local=importlib.import_module('fiscal_sentry.operations.local')
    app=local.make_local_app(api_env['settings']|{'local_demo':True,'seed_demo':True},b'x'*32,api_env['services'],private_key=signing_key)
    client=TestClient(app)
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
    local=importlib.import_module('fiscal_sentry.operations.local')
    with pytest.raises(ValueError):local.make_local_app(api_env['settings'],b'x'*32,api_env['services'],private_key=signing_key)
