"""R02: qualified source cells retain grain, missing periods and complete lineage."""
from copy import deepcopy
import json
from pathlib import Path
from urllib.parse import urlparse, unquote

import pyarrow.parquet as pq
import pytest

from fiscal_sentry.contracts.errors import CapabilityBlocked, IntegrityFailure
from fiscal_sentry.features.monthly import build_count_features


def file_path(artifact):
    return Path(unquote(urlparse(artifact['uri']).path))


def load_feature(result,month):
    table=pq.read_table(file_path(result['outputs'][0])).to_pylist()
    return next((row for row in table if str(row['month'])[:7]==month),None)


def test_features_preserve_missing_month_and_grain(sparse_month_input,run_context):
    result=build_count_features(sparse_month_input,run_context)
    assert load_feature(result,'2018-02') is None
    feature=load_feature(result,'2018-01')
    assert feature['lines']==30 and feature['cell_count']==2
    assert 'beneficiaries' not in feature
    assert result['state']=='complete'
    lineage=json.loads(file_path(result['outputs'][1]).read_text())
    assert len(lineage['features'][0]['locators'])==2
    assert lineage['primary_exclusions']=={'invalid_count':1}
    assert lineage['source_row_sets']==sparse_month_input['ledger']['row_sets']


@pytest.mark.parametrize('change',['missing','tampered_decision','wrong_facts','blocked','wrong_ledger'])
def test_invalid_or_missing_input(sparse_month_input,run_context,change):
    data=deepcopy(sparse_month_input)
    if change=='missing':
        del data['facts']
    elif change=='tampered_decision':
        data['capability']['status']='blocked'
    elif change=='wrong_facts':
        data['facts']['sha256']='f'*64
    elif change=='blocked':
        data['foundation_checks']['contract']='failed'
    else:
        data['quality_policy']['version']='wrong'
    with pytest.raises((ValueError,IntegrityFailure,CapabilityBlocked)):
        build_count_features(data,run_context)


def test_scope_and_provenance(sparse_month_input,run_context):
    wrong=run_context | {'revision_ids':['f'*64]}
    with pytest.raises(ValueError):
        build_count_features(sparse_month_input,wrong)
    result=build_count_features(sparse_month_input,run_context)
    assert result['scope']==sparse_month_input['ledger']['scope']
    assert result['snapshot_id']==run_context['snapshot_id']
    assert result['inputs'][0]['revision_id']=='a'*64
    assert result['aggregation_basis']=='sum_qualified_released_lines'
    assert result['policy_hashes']==run_context['policy_hashes']


def test_repeated_pure_build_preserves_output_identity(sparse_month_input,run_context):
    a=build_count_features(sparse_month_input,run_context)
    b=build_count_features(sparse_month_input,run_context)
    assert a['asset_version']==b['asset_version']
    assert a['outputs']==b['outputs']


def test_unknown_context_and_unsafe_limits(sparse_month_input,run_context):
    for extra in ({'override':True},{'resource_limits':{'threads':0,'memory_mb':1,'spill_mb':1,'timeout_seconds':1}}):
        with pytest.raises(ValueError):
            build_count_features(sparse_month_input,run_context | extra)


def test_normalized_identity_must_match_qualified_source(sparse_month_input,run_context,tmp_path):
    import hashlib
    import pyarrow as pa
    from fiscal_sentry.contracts.identity import input_fingerprint
    from fiscal_sentry.storage.artifacts import commit_artifact
    data=deepcopy(sparse_month_input)
    rows=pq.read_table(file_path(data['facts'])).to_pylist()
    rows[0]['billing_npi']='1999999984'
    path=tmp_path/'mismatched.parquet'
    pq.write_table(pa.Table.from_pylist(rows),path)
    data['facts']=commit_artifact(path,Path(run_context['artifact_root']),hashlib.sha256(path.read_bytes()).hexdigest())
    context=run_context | {'input_ids':sorted([data['facts']['sha256'],data['ledger']['ledger_id'],data['capability']['decision_id']])}
    keys=('revision_ids','reference_ids','transform_commit','policy_hashes','config_hashes','dependency_lock_hash','runtime_version','input_ids')
    context['fingerprint']=input_fingerprint({k:context[k] for k in keys})
    context['snapshot_id']=context['fingerprint']
    with pytest.raises(ValueError):
        build_count_features(data,context)


def test_count_policy_timestamp_round_trips(sparse_month_input,run_context):
    from datetime import datetime, timezone
    from fiscal_sentry.contracts.identity import input_fingerprint
    from fiscal_sentry.quality.eligibility import evaluate_capability
    data=deepcopy(sparse_month_input)
    data['capability']=evaluate_capability('count_history',{'ledger':data['ledger']},
        {'version':'dated-policy','expected_scope':data['ledger']['scope'],
         'as_of':datetime(2024,1,1,tzinfo=timezone.utc)})
    context=run_context | {'input_ids':sorted([data['facts']['sha256'],data['ledger']['ledger_id'],data['capability']['decision_id']]),
        'policy_hashes':sorted([data['ledger']['policy_hash'],data['capability']['policy_hash']])}
    keys=('revision_ids','reference_ids','transform_commit','policy_hashes','config_hashes','dependency_lock_hash','runtime_version','input_ids')
    context['fingerprint']=input_fingerprint({k:context[k] for k in keys})
    context['snapshot_id']=context['fingerprint']
    result=build_count_features(json.loads(json.dumps(data)),context)
    assert result['state']=='complete'
