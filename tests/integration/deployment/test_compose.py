"""Render Compose, then test its resolved security and dependency contracts."""
import json
import os
from pathlib import Path
import subprocess
import pytest


def config(*files,**env):
    command=['docker','compose']
    for file in files:command+=['-f',file]
    output=subprocess.run(command+['config','--format','json'],env=os.environ|env,text=True,capture_output=True,check=True)
    return json.loads(output.stdout)


def test_default_stack_is_loopback_private_and_automatically_initialized():
    value=config('compose.yaml');services=value['services']
    ports=[(name,port) for name,service in services.items() for port in service.get('ports',[])]
    assert len(ports)==1 and ports[0][0]=='edge'
    assert ports[0][1]['host_ip']=='127.0.0.1' and ports[0][1]['published']=='8080'
    assert services['database']['depends_on']['init-storage']['condition']=='service_completed_successfully'
    assert services['bootstrap']['depends_on']['database']['condition']=='service_healthy'
    for name in ('api','query-worker'):
        assert services[name]['depends_on']['bootstrap']['condition']=='service_completed_successfully'
        assert services[name]['user']=='10001:10001'
        assert services[name]['read_only'] is True
        assert services[name]['environment']['FRAUD_SCOUT_LOCAL_DEMO']=='true'
    assert all(vol['type']=='volume' for service in services.values() for vol in service.get('volumes',[]))
    assert services['api']['environment']['FRAUD_SCOUT_AUTH_MODE']=='oidc'
    builders=[service for service in services.values() if 'build' in service]
    assert len({service['image'] for service in builders})==len(builders)


def test_port_and_external_readonly_overrides_require_explicit_root(tmp_path):
    value=config('compose.yaml',FRAUD_SCOUT_PORT='8181');assert value['services']['edge']['ports'][0]['published']=='8181'
    value=config('compose.yaml','deploy/compose.raw.yaml',HHS_DATA_ROOT=str(tmp_path))
    for name in ('bootstrap','api','query-worker'):
        service=value['services'][name]
        mount=next(vol for vol in service['volumes'] if vol['target']=='/srv/fraud_scout/raw')
        assert mount['type']=='bind' and mount['read_only'] is True
        assert service['environment']['FRAUD_SCOUT_SEED_DEMO']=='false'
    with pytest.raises(subprocess.CalledProcessError):config('compose.yaml','deploy/compose.raw.yaml',HHS_DATA_ROOT='')


def test_real_demo_explicit_overlay_preserves_readonly_mounts_and_pins_code(tmp_path):
    value=config('compose.yaml','deploy/compose.raw.yaml','deploy/compose.real-demo.yaml',HHS_DATA_ROOT=str(tmp_path),FRAUD_SCOUT_BUILD_COMMIT='a'*40)
    for name in ('bootstrap','api','query-worker'):
        service=value['services'][name]
        assert service['environment']['FRAUD_SCOUT_REAL_DEMO']=='true'
        assert service['environment']['FRAUD_SCOUT_BUILD_COMMIT']=='a'*40
        assert service['environment']['FRAUD_SCOUT_SEED_DEMO']=='false'
        assert next(vol for vol in service['volumes'] if vol['target']=='/srv/fraud_scout/raw')['read_only'] is True
    with pytest.raises(subprocess.CalledProcessError):config('compose.yaml','deploy/compose.raw.yaml','deploy/compose.real-demo.yaml',HHS_DATA_ROOT=str(tmp_path),FRAUD_SCOUT_BUILD_COMMIT='')
