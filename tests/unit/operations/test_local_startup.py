import importlib
from pathlib import Path
import pytest
from tests.unit.operations.test_startup import environment
from fraud_buster.operations.bootstrap import initialize_secrets
from fraud_buster.operations.startup import load_settings


def env(tmp_path):
    values=environment(tmp_path);root=tmp_path/'secrets';initialize_secrets(root)
    return values|{'FRAUD_BUSTER_LOCAL_DEMO':'true','FRAUD_BUSTER_SECRET_ROOT':str(root)}


def test_requires_explicit_local_profile(tmp_path):
    local=importlib.import_module('fraud_buster.operations.local')
    values=env(tmp_path)
    with pytest.raises(ValueError,match='explicit'):local.load_local_settings(values|{'FRAUD_BUSTER_LOCAL_DEMO':'false'})
    settings,secret=local.load_local_settings(values)
    assert settings['auth_mode']=='oidc' and settings['local_demo'] is True
    assert settings['oidc_issuer']=='https://local.fraud-buster.invalid'
    assert len(secret)>=32


def test_shared_startup_refuses_demo_flag(tmp_path):
    with pytest.raises(ValueError,match='local'):load_settings(env(tmp_path))


def test_external_data_requires_fixture_disable(tmp_path):
    local=importlib.import_module('fraud_buster.operations.local');values=env(tmp_path)
    with pytest.raises(ValueError,match='seeding'):local.load_local_settings(values|{'FRAUD_BUSTER_EXTERNAL_RAW':'true'})
    settings,_=local.load_local_settings(values|{'FRAUD_BUSTER_EXTERNAL_RAW':'true','FRAUD_BUSTER_SEED_DEMO':'false'})
    assert settings['seed_demo'] is False


@pytest.mark.parametrize('flag',['FRAUD_BUSTER_EXTERNAL_RAW','FRAUD_BUSTER_SEED_DEMO'])
def test_invalid_boolean_configuration_is_refused(tmp_path,flag):
    from fraud_buster.operations.local import load_local_settings
    with pytest.raises(ValueError):load_local_settings(env(tmp_path)|{flag:'yes'})


def test_real_factory_reads_persisted_signer_and_reports_catalog_outage(tmp_path,monkeypatch):
    from fastapi.testclient import TestClient
    from fraud_buster.operations.local import create_local_application
    values=env(tmp_path)|{'DATABASE_URL':'postgresql://postgres@127.0.0.1:1/fraud_buster'}
    for name,value in values.items():monkeypatch.setenv(name,value)
    client=TestClient(create_local_application(),base_url="http://127.0.0.1")
    assert client.get('/health/live').status_code==200
    assert client.get('/health/ready').status_code==503
    assert client.post('/v1/demo/session',json={'persona':'analyst'}).status_code==200
    assert client.get('/v1/session').status_code==503


def test_external_root_must_be_readable_at_startup(tmp_path):
    from fraud_buster.operations.local import load_local_settings
    values=env(tmp_path)|{'FRAUD_BUSTER_EXTERNAL_RAW':'true','FRAUD_BUSTER_SEED_DEMO':'false'}
    raw=Path(values['HHS_DATA_ROOT']);raw.chmod(0)
    try:
        with pytest.raises((OSError,ValueError)):load_local_settings(values)
    finally:raw.chmod(0o700)
    settings,_=load_local_settings(values)
    assert settings['external_raw'] and not settings['seed_demo']


def test_real_demo_is_explicit_and_pins_code_and_cohort(tmp_path):
    from fraud_buster.operations.local import load_local_settings
    values=env(tmp_path)|{'FRAUD_BUSTER_REAL_DEMO':'true','FRAUD_BUSTER_LOCAL_DEMO':'true'}
    with pytest.raises(ValueError):load_local_settings(values)
    values|={'FRAUD_BUSTER_EXTERNAL_RAW':'true','FRAUD_BUSTER_SEED_DEMO':'false'}
    with pytest.raises(ValueError):load_local_settings(values)
    settings,_=load_local_settings(values|{'FRAUD_BUSTER_BUILD_COMMIT':'a'*40})
    assert settings['real_demo'] is True and settings['demo_cohort']=='hhs-demo-2024-11'
    with pytest.raises(ValueError):load_settings(values|{'FRAUD_BUSTER_LOCAL_DEMO':'false'})
