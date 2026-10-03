"""R02: qualified source cells retain grain, missing periods and complete lineage."""
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlparse, unquote

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fiscal_sentry.contracts.errors import CapabilityBlocked, IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id, input_fingerprint
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.eligibility import evaluate_capability
from fiscal_sentry.storage.artifacts import commit_artifact
from fiscal_sentry.features.monthly import build_count_features


def file_path(artifact):
    return Path(unquote(urlparse(artifact['uri']).path))


@pytest.fixture
def sparse_month_input(tmp_path):
    artifact_root=tmp_path/'artifacts'
    artifact_root.mkdir()
    rows=[]
    for i,(servicing,lines) in enumerate([('1234567893',12),('1999999984',18)]):
        rows.append({'source_revision_id':'a'*64,'row_group':0,'row_in_group':i,'physical_ordinal':i,
            'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':i}),
            'dataset':'hcpcs','program':'Medicaid','policy_hash':'b'*64,'flags':[],
            'billing_npi_raw':'1234567893','billing_npi':'1234567893',
            'servicing_npi_raw':servicing,'servicing_npi':servicing,'hcpcs':'A0001',
            'service_month':date(2018,1,1),'released_lines':lines,'beneficiaries':11,'amount_status':'nonfinite'})
    # Ordinary invalid count excluded, without a suppressed released count.
    rows.append(rows[0] | {'row_in_group':2,'physical_ordinal':2,'hcpcs':'A0002','released_lines':None,
        'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':2})})
    path=tmp_path/'facts.parquet'
    pq.write_table(pa.Table.from_pylist(rows),path)
    artifact=commit_artifact(path,artifact_root,hashlib.sha256(path.read_bytes()).hexdigest())
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':['a'*64],'cohort':'fictional'}
    policy={'version':'quality-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,
        'suppression_basis':'synthetic'}
    ledger=build_ledger(rows,'count_history',policy)
    decision=evaluate_capability('count_history',{'ledger':ledger},{'version':'decision-v1','expected_scope':scope})
    return {'contract_version':1,'facts':artifact,'quality_policy':policy,'ledger':ledger,'capability':decision,
        'foundation_checks':{'contract':'passed'}}


def context_for(data,tmp_path,**changes):
    root=tmp_path/'builds'
    root.mkdir(exist_ok=True)
    artifact_root=tmp_path/'artifacts'
    artifact_root.mkdir(exist_ok=True)
    semantic={'revision_ids':data['ledger']['scope']['revision_ids'],'reference_ids':[],
        'transform_commit':'c'*40,'policy_hashes':sorted([data['ledger']['policy_hash'],data['capability']['policy_hash']]),
        'config_hashes':['d'*64],'dependency_lock_hash':'e'*64,'runtime_version':'3.12.14',
        'input_ids':sorted([data['facts']['sha256'],data['ledger']['ledger_id'],data['capability']['decision_id']])}
    return semantic | {'run_id':str(uuid4()),'attempt':1,'fingerprint':input_fingerprint(semantic),
        'snapshot_id':input_fingerprint(semantic),'build_root':str(root),'artifact_root':str(artifact_root),
        'owner_token':str(uuid4()),'resource_limits':{'threads':4,'memory_mb':256,'spill_mb':256,
        'timeout_seconds':120}} | changes


@pytest.fixture
def run_context(sparse_month_input,tmp_path):
    return context_for(sparse_month_input,tmp_path)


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
