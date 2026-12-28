from api_fixture import api_publication, api_clean, signing_key, api_env  # noqa: F401
import pytest


@pytest.fixture
def operator(api_env):
    return dict(sub='robot', roles=['administrator','analyst'],
                data_scopes=[{k:api_env['scope'][k] for k in ('dataset','program','provider_role','cohort')}])


@pytest.fixture
def policy(api_env):
    return dict(channel='pilot', approved_channels=['pilot'], mode='live',
                approved_rules=[p['context']['batch_context']['rule']['rule_hash']
                                for p in (api_env['publication'],api_env['clean'])],
                as_of='2026-10-20', owner='ops', revision='pilot-v1')
