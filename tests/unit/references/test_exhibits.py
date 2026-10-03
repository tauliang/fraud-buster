"""Immutable R002 exhibits replay from complete pinned publisher records."""
import hashlib,json
from pathlib import Path
from datetime import date
from copy import deepcopy
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.storage.artifacts import commit_artifact
from fiscal_sentry.references.exhibits import build_exhibit, verify_exhibit
from fiscal_sentry.references.adapters import resolve_policy
from fiscal_sentry.detection.registry import resolve_rule
from fiscal_sentry.contracts.errors import IntegrityFailure


def source(tmp_path,kind='revoked',effective='2020-02-15',empty=False):
    root=tmp_path/'artifacts';root.mkdir(exist_ok=True)
    adapter=json.loads(Path(f'config/adapters/{kind}.v1.json').read_text())
    logical={'npi':'1234567893','state':'NY','reason':'Synthetic revocation','enrollment_id':'fictional',
      'raw_effective_date':date.fromisoformat(effective),'raw_bar_expiration':date(2026,12,31),
      'status_code':'A','status_description':'Synthetic active','raw_start':date(2020,1,1),'raw_end':date(2020,12,31)}
    types={'string':pa.string(),'date32[day]':pa.date32()}
    schema=pa.schema([(name,types[item['type']]) for name,item in adapter['required_columns'].items()])
    rows=[{name:logical.get(item['logical'],'Fictional') for name,item in adapter['required_columns'].items()}]
    path=tmp_path/f'{kind}-{effective}.parquet';pq.write_table(pa.Table.from_pylist([] if empty else rows,schema=schema),path)
    artifact=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())
    adapter['pinned_artifact_sha256']=artifact['sha256']
    revision=canonical_id('dataset_revision',{'dataset_id':adapter['dataset_id'],'artifact_hash':artifact['sha256']})
    return {'revision_id':revision,'artifact':artifact,'adapter':adapter,'metadata':{'cohort':'fictional','observed':'2026-03-02'}}


def setup(tmp_path,sources=None):
    policy=json.loads(Path('config/status-mappings/synthetic.v1.json').read_text())
    subject={'npi':'1234567893','role':'billing','program':'Medicaid','dataset':'hcpcs','cohort':'fictional','revision_ids':['a'*64],'state':None}
    rule=resolve_rule('R002',{'implementation_commit':'d'*40,'reference_policy_hash':resolve_policy(policy)[1],
      'categories':['conflicting_status','contemporaneous_action','boundary_ambiguity'],
      'selection_reviewer':'fictional-reviewer','selection_evidence':'synthetic acceptance'})
    return subject,policy,rule,[source(tmp_path)] if sources is None else sources


def test_retry_version_change_and_dated_exhibits(tmp_path):
    subject,policy,rule,sources=setup(tmp_path)
    result=build_exhibit('f'*64,subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')
    assert result==build_exhibit('f'*64,subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')
    payload=verify_exhibit(result)
    assert payload['evaluation']['candidate']['categories']==['contemporaneous_action','boundary_ambiguity']
    assert payload['match']['source_cell_multiplier']==1
    assert payload['match']['exhibits'][0]['source_dates']['observed']=='2026-03-02'
    assert payload['match']['reference_scopes'][0]['program']=='Medicare'
    newer=build_exhibit('f'*64,subject,'2020-02',[source(tmp_path,effective='2026-01-01')],policy,rule,tmp_path/'artifacts')
    assert newer['exhibit_id']!=result['exhibit_id']
    assert verify_exhibit(newer)['evaluation']['candidate'] is None
    assert verify_exhibit(result)==payload


def test_partial_failure_and_missing_mapping(tmp_path):
    subject,policy,rule,sources=setup(tmp_path)
    result=build_exhibit('f'*64,subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')
    path=Path(sources[0]['artifact']['root'])/'objects'/'sha256'/sources[0]['artifact']['sha256'][:2]/sources[0]['artifact']['sha256']
    path.chmod(0o644);path.write_bytes(b'corrupt')
    with pytest.raises(IntegrityFailure):verify_exhibit(result)
    with pytest.raises(IntegrityFailure):build_exhibit('f'*64,subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')


def test_empty_revision_is_pinned_and_scope_cannot_cross_cohorts(tmp_path):
    subject,policy,rule,sources=setup(tmp_path,[source(tmp_path,empty=True)])
    result=build_exhibit('f'*64,subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')
    payload=verify_exhibit(result)
    assert payload['evaluation']['counts'] is None
    assert payload['reference_scopes'][0]['revision_ids']==[sources[0]['revision_id']]
    bad=deepcopy(sources);bad[0]['metadata']['cohort']='live'
    with pytest.raises(ValueError):build_exhibit('f'*64,subject,'2020-02',bad,policy,rule,tmp_path/'artifacts')

def test_blocked_policy_budgets_schema_and_identity(tmp_path):
    subject,policy,rule,sources=setup(tmp_path)
    blocked=json.loads(Path('config/status-mappings/hhs-unqualified.v1.json').read_text())
    result=build_exhibit('f'*64,subject,'2020-02',sources,blocked,rule,tmp_path/'artifacts')
    assert verify_exhibit(result)['evaluation']['outcome']=='blocked'
    assert verify_exhibit(result)['evaluation']['counts'] is None
    for altered in ([],sources*2,[sources[0]|{'revision_id':'e'*64}],
        [sources[0]|{'artifact':sources[0]['artifact']|{'bytes':101*1024**2}}],
        [sources[0]|{'adapter':sources[0]['adapter']|{'program':'Medicaid'}}],
        [sources[0]|{'metadata':{'cohort':'fictional'}}]):
        with pytest.raises((ValueError,IntegrityFailure)):
            build_exhibit('f'*64,subject,'2020-02',altered,policy,rule,tmp_path/'artifacts')
    with pytest.raises(ValueError):build_exhibit('invalid',subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')
    with pytest.raises(ValueError):build_exhibit('f'*64,subject|{'dataset':'ndc'},'2020-02',sources,policy,rule,tmp_path/'artifacts')
    forged=result|{'exhibit_id':'e'*64}
    with pytest.raises(IntegrityFailure):verify_exhibit(forged)
    bad=deepcopy(sources);bad[0]['adapter']['required_columns']['NPI']['type']='int64'
    with pytest.raises(ValueError):build_exhibit('f'*64,subject,'2020-02',bad,policy,rule,tmp_path/'artifacts')


def test_enrollment_preserves_originals_and_complete_population_budget(tmp_path):
    subject,policy,rule,sources=setup(tmp_path,[source(tmp_path,'enrollment'),source(tmp_path)])
    result=build_exhibit('f'*64,subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')
    payload=verify_exhibit(result)
    assert len(payload['reference_scopes'])==2 and len(payload['match']['exhibits'])==2
    policy['max_reference_rows']=1
    with pytest.raises(IntegrityFailure):build_exhibit('f'*64,subject,'2020-02',sources,policy,rule,tmp_path/'artifacts')
