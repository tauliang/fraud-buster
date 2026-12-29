from copy import deepcopy
import pyarrow.parquet as pq
import pytest
from fraud_buster.storage.mounts import artifact_path
from fraud_buster.investigations.curation import qualify_population
from fraud_buster.investigations.references import qualify_references


def build(e,rows=None):
    from fraud_buster.investigations.features import build_investigation_features
    p=e['prepare'](rows) if rows is not None else e['protocol']
    return build_investigation_features(qualify_population(p,e['settings']),qualify_references(p,e['settings']),p,e['settings'])


def data(result,key):return [r for a in result['payload'][key] for r in pq.read_table(artifact_path(a)).to_pylist()]


def test_cell_beneficiary_ratios_do_not_use_summed_unique_counts(investigation_env):
    e=investigation_env;rows=deepcopy(e['rows']);rows.append(rows[0]|{'SERVICING_PROVIDER_NPI_NUM':'1000000004','TOTAL_CLAIM_LINES':120})
    result=build(e,rows);f=next(r for r in data(result,'feature_partitions') if r['billing_npi']=='1234567893' and r['service_month']=='2018-01')
    assert f['released_lines']==140
    assert f['cell_lines_per_beneficiary']==(20/12+120/12)/2
    assert 'total_unique_beneficiaries' not in f


def test_missing_history_is_not_zero_growth(investigation_env):
    e=investigation_env;rows=[r for r in e['rows'] if r['CLAIM_FROM_MONTH']!='2018-04']
    result=build(e,rows)
    assert not data(result,'rule_candidates')
    assert all(r['eligibility']=='not_evaluable_history' for r in data(result,'feature_partitions'))


def test_role_edges_are_not_ownership_edges(investigation_env):
    result=build(investigation_env)
    edges=data(result,'edge_partitions')
    assert len(edges)==18 and all(r['edge_type']=='observed_role_cooccurrence' for r in edges)
    assert all(r['source_role']=='billing' and r['target_role']=='servicing' for r in edges)


def test_feature_and_edge_outputs_reconcile_qualified_population(investigation_env):
    result=build(investigation_env)
    assert result['state']=='complete',result
    rows=data(result,'feature_partitions');candidates=data(result,'rule_candidates')
    assert len(rows)==18 and len(candidates)==1
    assert result['coverage']['eligible_observations']==2
    assert result['coverage']['not_evaluable_observations']==16
    assert candidates[0]['hypothesis']=='persistent_growth'
    assert candidates[0]['minimum_ratio']==6


def test_growth_threshold_uses_exact_counts_above_float_precision(investigation_env):
    e=investigation_env;baseline=2**53+3
    rows=[r|{'TOTAL_CLAIM_LINES':baseline if int(r['CLAIM_FROM_MONTH'][-2:])<=6 else 4*baseline+1}
          for r in e['rows'] if r['BILLING_PROVIDER_NPI_NUM']=='1234567893']
    result=build(e,rows)
    assert len(data(result,'rule_candidates'))==1


def test_exclusion_screen_preserves_roles_and_month_boundaries(investigation_env):
    from test_references import prepared,fact
    from fraud_buster.investigations.features import build_investigation_features
    e=investigation_env
    p=prepared(e,[fact(npi='1999999984',roles=['servicing'],start='2018-01-01',end='2018-04-01'),
                  fact(npi='1234567893',roles=['prescribing'],end=None)])
    result=build_investigation_features(qualify_population(p,e['settings']),qualify_references(p,e['settings']),p,e['settings'])
    candidates=data(result,'rule_candidates')
    contexts=[r for r in candidates if r['hypothesis']=='dated_exclusion_activity_context']
    assert len(contexts)==6
    assert {r['service_month'] for r in contexts}=={'2018-01','2018-02','2018-03'}
    assert all(r['context_role']=='servicing' and r['context_npi']=='1999999984' for r in contexts)
    assert all(r['reference_fact_ids'] and r['interpretation']=='activity_context_not_confirmed_payment_or_fraud' for r in contexts)


def test_overlapping_family_mappings_fail_without_multiplying_population(investigation_env):
    from fraud_buster.investigations.features import build_investigation_features
    from fraud_buster.investigations.io import store_json
    from fraud_buster.investigations.contracts import make_manifest
    e=investigation_env;p=e['protocol'];q=qualify_population(p,e['settings']);r=qualify_references(p,e['settings'])
    mapping=dict(code='A0001',family='overlap',start='2010-01',end='2030-01',known_at='2010-01-01')
    artifact=store_json([mapping,mapping|dict(family='other')],e['settings'])
    r=make_manifest('references',p,r['payload']|dict(family_mapping=[artifact]))
    result=build_investigation_features(q,r,p,e['settings'])
    assert result['state']=='failed' and result['payload'] is None


def test_no_selected_source_cells_cannot_produce_complete_features(investigation_env):
    e=investigation_env
    result=build(e,[r|dict(BILLING_PROVIDER_NPI_NUM=None) for r in e['rows']])
    assert result['state']=='failed' and result['payload'] is None


def test_feature_failure_retains_progress_and_named_budget_diagnostic(investigation_env,monkeypatch):
    import duckdb
    import fraud_buster.investigations.features as module
    from fraud_buster.investigations.io import load_json
    e=investigation_env;p=e['protocol'];s=e['settings'];q=qualify_population(p,s);r=qualify_references(p,s)
    def exhausted(*args,**kwargs):raise duckdb.OutOfMemoryException('Synthetic bounded-worker memory failure')
    monkeypatch.setattr(module,'copy_table',exhausted)
    result=module.build_investigation_features(q,r,p,s)
    assert result['state']=='failed' and result['payload'] is None
    assert 'feature_memory_budget_exceeded' in result['reasons']
    assert result['coverage']['input_rows']==18 and result['coverage']['failed_partitions']==1
    diagnostic=load_json(result['artifacts'][0])
    assert diagnostic['exception_type']=='OutOfMemoryException'
    assert diagnostic['completed_partitions']==0 and diagnostic['bucket_index']==0


@pytest.mark.parametrize('kind,reason',[
    ('interrupt','feature_execution_interrupted'),('process','feature_process_memory_budget_exceeded'),('spill','feature_spill_budget_exceeded')])
def test_feature_failure_distinguishes_resource_stops(investigation_env,monkeypatch,kind,reason):
    import duckdb
    import fraud_buster.investigations.features as module
    e=investigation_env;p=e['protocol'];s=e['settings'];q=qualify_population(p,s);r=qualify_references(p,s)
    def stopped(*args,**kwargs):
        if kind=='interrupt':raise duckdb.InterruptException('Synthetic interrupted query')
        if kind=='process':raise ValueError('Investigation process memory budget exceeded')
        raise duckdb.IOException('Synthetic max_temp_directory_size budget failure')
    monkeypatch.setattr(module,'copy_table',stopped)
    result=module.build_investigation_features(q,r,p,s)
    assert result['state']=='failed' and result['reasons']==[reason]


def test_counterparty_shares_exclude_missing_roles_without_altering_v1(investigation_env):
    e=investigation_env
    rows=deepcopy(e['rows'])
    rows[0]['TOTAL_CLAIM_LINES']=50
    rows.extend([rows[0] | dict(SERVICING_PROVIDER_NPI_NUM=partner,TOTAL_CLAIM_LINES=lines)
                 for partner,lines in [(None,900),('1000000004',50)]])
    result=build(e,rows)
    month=next(r for r in data(result,'feature_partitions')
               if r['billing_npi']==rows[0]['BILLING_PROVIDER_NPI_NUM'] and r['service_month']=='2018-01')
    assert month['known_role_fraction']==.1
    assert month['largest_cell_share']==month['counterparty_concentration']==.9
    assert month['known_provider_concentration']==.5
    assert month['concentration_version']==2
