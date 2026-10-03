"""R04: known role pairs and unknown counterparties conserve observed lines."""
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import hashlib,json
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fiscal_sentry.contracts.identity import canonical_id,canonical_json,input_fingerprint
from fiscal_sentry.features.relationships import build_edges
from fiscal_sentry.storage.artifacts import commit_artifact
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.contracts.errors import CapabilityBlocked,IntegrityFailure


def relationship_input(root,rows=None,reference_changes=None):
    root.mkdir(parents=True,exist_ok=True)
    artifacts=root/'artifacts';artifacts.mkdir(exist_ok=True)
    builds=root/'builds';builds.mkdir(exist_ok=True)
    rows=rows if rows is not None else [
      {'billing_npi':'1234567893','prescribing_npi':'1999999984','ndc':'00123456789','service_month':'2020-02','released_lines':12,'beneficiaries':11,'source_amount':float('nan')},
      {'billing_npi':'0000000000','prescribing_npi':'1999999984','ndc':'00123456789','service_month':'2020-02','released_lines':24,'beneficiaries':11,'source_amount':999.0}]
    adapter=json.loads(Path('config/adapters/ndc.v1.json').read_text())
    schema=pa.schema([(name,{'string':pa.string(),'int64':pa.int64(),'double':pa.float64()}[col['type']]) for name,col in adapter['required_columns'].items()])
    rawrows=[{name:row[col['logical']] for name,col in adapter['required_columns'].items()} for row in rows]
    path=root/'source.parquet';pq.write_table(pa.Table.from_pylist(rawrows,schema=schema),path,row_group_size=64)
    raw=commit_artifact(path,artifacts,hashlib.sha256(path.read_bytes()).hexdigest());adapter['pinned_artifact_sha256']=raw['sha256']
    revision=canonical_id('dataset_revision',{'dataset_id':adapter['dataset_id'],'artifact_hash':raw['sha256']})
    reference={'contract_version':1,'version':'synthetic-products-v1','source_semantics':'raw_exact','fixture_only':True,
      'observed':'2026-03-02','reviewer':'fictional-reviewer','review_evidence':'synthetic product fixture',
      'mappings':[{'raw_ndc':'00123456789','product_id':'fictional-product-1','start':'2018-01-01','end_exclusive':'2025-01-01'}]}| (reference_changes or {})
    path=root/'products.json';path.write_bytes(canonical_json(reference));ref=commit_artifact(path,artifacts,hashlib.sha256(path.read_bytes()).hexdigest())
    scope={'dataset':'ndc','program':'Medicaid','provider_role':'billing','cohort':'fictional','revision_ids':[revision]}
    policy={'version':'synthetic-relationships-v1','scope':scope,'minimum_lines':1,'minimum_beneficiaries':1,
      'suppression_basis':'synthetic reviewed released-cell limits','duplicate_grain_mode':'reject','max_rows':10000}
    data={'contract_version':1,'source':{'revision_id':revision,'artifact':raw,'adapter':adapter,'source_dates':{'observed':'2026-07-24'}},
      'product_reference':ref,'normalization_policy':{'version':'synthetic-v1'},'quality_policy':policy,'foundation_checks':{'integrity':'passed','schema':'passed'}}
    return data,context(data,artifacts,builds)


def context(data,artifacts,builds):
    semantic={'revision_ids':data['quality_policy']['scope']['revision_ids'],
      'reference_ids':[canonical_id('product_reference',{'sha256':data['product_reference']['sha256']})],
      'transform_commit':'c'*40,'policy_hashes':sorted([canonical_id('relationship_policy',data['quality_policy']),canonical_id('normalization_policy',data['normalization_policy'])]),
      'config_hashes':sorted([canonical_id('relationship_adapter',data['source']['adapter']),canonical_id('relationship_source_dates',data['source']['source_dates'])]),
      'dependency_lock_hash':'e'*64,'runtime_version':'3.12.14',
      'input_ids':sorted([data['source']['artifact']['sha256'],data['product_reference']['sha256']])}
    return semantic|{'run_id':str(uuid4()),'attempt':1,'fingerprint':input_fingerprint(semantic),'snapshot_id':input_fingerprint(semantic),
      'build_root':str(builds),'artifact_root':str(artifacts),'owner_token':str(uuid4()),
      'resource_limits':{'threads':4,'memory_mb':256,'spill_mb':256,'timeout_seconds':60}}


def test_unknown_counterparties_are_in_coverage_not_edges(tmp_path):
    missing_role_input,run_context=relationship_input(tmp_path)
    result=build_edges(missing_role_input,run_context)
    assert result['edge_lines']==12
    assert result['unknown_counterparty_lines']==24
    assert result['concentration_scope']=='known_subset'
    edges=pq.read_table(artifact_path(result['outputs'][0])).to_pylist()
    assert len(edges)==1 and edges[0]['released_lines']==12
    assert edges[0]['known_denominator_lines']==12 and edges[0]['concentration']=={'numerator':12,'denominator':12}
    assert edges[0]['raw_ndc']=='00123456789' and 'beneficiaries' not in edges[0] and 'amount' not in edges[0]
    coverage=result['coverage'][0]
    assert coverage['unknown_fraction']=={'numerator':24,'denominator':36}
    assert result['source_rows']==2


def test_invalid_or_missing_input(tmp_path):
    data,run=relationship_input(tmp_path)
    with pytest.raises(ValueError):build_edges({},run)
    with pytest.raises(ValueError):build_edges(data,run|{'fingerprint':'f'*64})
    bad=deepcopy(data);bad['source']['revision_id']='f'*64
    with pytest.raises(ValueError):build_edges(bad,run)
    unknown,run=relationship_input(tmp_path/'unknown',reference_changes={'source_semantics':'unknown'})
    with pytest.raises(CapabilityBlocked):build_edges(unknown,run)
    unavailable,run=relationship_input(tmp_path/'unreviewed',reference_changes={'reviewer':None,'review_evidence':None})
    with pytest.raises(CapabilityBlocked):build_edges(unavailable,run)


def test_scope_and_provenance(tmp_path):
    data,run=relationship_input(tmp_path)
    result=build_edges(data,run)
    assert result['scope']==data['quality_policy']['scope'] and result['snapshot_id']==run['snapshot_id']
    assert result['reference_observed']=='2026-03-02' and result['source_observed']=='2026-07-24'
    assert result['status']=='exploratory' and result['edge_meaning']=='observed role co-occurrence'
    lineage=json.loads(artifact_path(result['outputs'][1]).read_bytes())
    assert len(lineage['rows'])==2 and lineage['rows'][1]['original']['beneficiaries']==11
    assert all(row['locator']['source_revision_id']==data['source']['revision_id'] for row in lineage['rows'])


@pytest.mark.parametrize('value',[None,'0000000000','1234567890','invalid'])
def test_counterparty_placeholders_and_zero_denominator(tmp_path,value):
    rows=[{'billing_npi':value,'prescribing_npi':'1999999984','ndc':'00123456789','service_month':'2020-02','released_lines':24,'beneficiaries':11,'source_amount':1.0}]
    data,run=relationship_input(tmp_path,rows)
    result=build_edges(data,run)
    assert result['edge_lines']==0 and result['unknown_counterparty_lines']==24
    assert result['coverage'][0]['known_denominator_lines']==0
    assert result['coverage'][0]['concentration_status']=='not_evaluable'
    assert pq.read_table(artifact_path(result['outputs'][0])).num_rows==0


def test_product_dates_unmapped_and_source_failure(tmp_path):
    data,run=relationship_input(tmp_path,reference_changes={'mappings':[]})
    with pytest.raises(CapabilityBlocked):build_edges(data,run)
    data,run=relationship_input(tmp_path/'dated',reference_changes={'mappings':[{'raw_ndc':'00123456789','product_id':'fixture','start':'2020-03-01','end_exclusive':None}]})
    with pytest.raises(CapabilityBlocked):build_edges(data,run)
    data,run=relationship_input(tmp_path/'corrupt')
    source=artifact_path(data['source']['artifact']);source.chmod(0o644);source.write_bytes(b'corrupt')
    with pytest.raises(IntegrityFailure):build_edges(data,run)


def test_monthly_product_interval_must_cover_whole_month(tmp_path):
    data,run=relationship_input(tmp_path,reference_changes={'mappings':[{'raw_ndc':'00123456789','product_id':'fixture','start':'2020-01-01','end_exclusive':'2020-02-15'}]})
    with pytest.raises(CapabilityBlocked):build_edges(data,run)


def test_normalized_duplicate_grain_cannot_double_count(tmp_path):
    row={'billing_npi':'1234567893','prescribing_npi':'1999999984','ndc':'00123456789','service_month':'2020-02','released_lines':12,'beneficiaries':11,'source_amount':1.0}
    data,run=relationship_input(tmp_path,[row,row|{'billing_npi':'1234567893 '}])
    with pytest.raises(CapabilityBlocked):build_edges(data,run)


def test_missing_prescriber_is_billing_coverage_not_a_dummy_edge(tmp_path):
    row={'billing_npi':'1234567893','prescribing_npi':'1999999984','ndc':'00123456789','service_month':'2020-02','released_lines':12,'beneficiaries':11,'source_amount':1.0}
    data,run=relationship_input(tmp_path,[row,row|{'prescribing_npi':None,'released_lines':24}])
    result=build_edges(data,run)
    assert result['edge_lines']==12 and result['unknown_counterparty_lines']==24
    assert result['billing_coverage'][0]['unknown_counterparty_lines']==24
    assert result['billing_coverage'][0]['unknown_fraction']=={'numerator':24,'denominator':36}
    assert pq.read_table(artifact_path(result['outputs'][0])).num_rows==1
