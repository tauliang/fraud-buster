import importlib
from pathlib import Path
import pytest
from tests.unit.operations.test_startup import environment
from fiscal_sentry.operations.bootstrap import initialize_secrets
from fiscal_sentry.operations.startup import load_settings


def env(tmp_path):
    values=environment(tmp_path);root=tmp_path/'secrets';initialize_secrets(root)
    return values|{'FISCAL_LOCAL_DEMO':'true','FISCAL_SECRET_ROOT':str(root)}


def test_requires_explicit_local_profile(tmp_path):
    local=importlib.import_module('fiscal_sentry.operations.local')
    values=env(tmp_path)
    with pytest.raises(ValueError,match='explicit'):local.load_local_settings(values|{'FISCAL_LOCAL_DEMO':'false'})
    settings,secret=local.load_local_settings(values)
    assert settings['auth_mode']=='oidc' and settings['local_demo'] is True
    assert settings['oidc_issuer']=='https://local.fiscal-sentry.invalid'
    assert len(secret)>=32


def test_shared_startup_refuses_demo_flag(tmp_path):
    with pytest.raises(ValueError,match='local'):load_settings(env(tmp_path))


def test_external_data_requires_fixture_disable(tmp_path):
    local=importlib.import_module('fiscal_sentry.operations.local');values=env(tmp_path)
    with pytest.raises(ValueError,match='seeding'):local.load_local_settings(values|{'FISCAL_EXTERNAL_RAW':'true'})
    settings,_=local.load_local_settings(values|{'FISCAL_EXTERNAL_RAW':'true','FISCAL_SEED_DEMO':'false'})
    assert settings['seed_demo'] is False
