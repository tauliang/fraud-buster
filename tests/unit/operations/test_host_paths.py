import json
import pytest
from fraud_buster.operations.host_paths import check_attestation,validate_host_roots
from test_startup import environment
from fraud_buster.operations.startup import load_settings

@pytest.mark.parametrize('payload',[{},None,{'raw':'relative','build':'/b','artifact':'/a','dagster':'/d'},
    {'raw':'/raw','build':'/a/../b','artifact':'/a','dagster':'/d'},
    {'raw':123,'build':'/b','artifact':'/a','dagster':'/d'}])
def test_invalid_attestation_is_refused(payload):
    with pytest.raises(ValueError):check_attestation(payload)


def test_startup_refuses_overlapping_attested_host_roots(tmp_path):
    env=environment(tmp_path)
    with pytest.raises(ValueError):load_settings(env|{'FRAUD_BUSTER_HOST_ROOTS_JSON':json.dumps({'raw':'/raw','build':'/raw/build','artifact':'/a','dagster':'/d'})})


def test_missing_relative_or_file_host_root_is_refused(tmp_path):
    for value in (None,'relative',str(tmp_path/'missing')):
        with pytest.raises((ValueError,OSError)):validate_host_roots({'HHS_DATA_ROOT':value})
    file=tmp_path/'file';file.touch()
    with pytest.raises(ValueError):validate_host_roots({'HHS_DATA_ROOT':str(file)})
