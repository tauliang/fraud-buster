from copy import deepcopy
import json
from uuid import uuid4
import pytest
from monetary_fixture import feature_input,approved,repin
from fiscal_sentry.features.monetary import build_monetary_features
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.contracts.errors import IntegrityFailure


def test_metric_class_and_population_are_explicit(tmp_path):
    m,c=feature_input(tmp_path);result=build_monetary_features(m,c)
    assert result['status']=='available' and result['metric_class']=='qualified_observed_exposure'
    assert result['confirmed_improper_payment'] is None
    assert result['source_amount']=='115.01' and result['qualified_observed_exposure']=='15.01'
    assert result['benchmark_amount']=='24.00' and result['benchmark_difference']=='-8.99'
    assert result['coverage']['input_rows']==3 and result['coverage']['selected_rows']==2
    assert result['coverage']['primary_exclusions']=={'invalid_count':1}
    evidence=json.loads(artifact_path(result['outputs'][1]).read_bytes())
    assert evidence['policy']==m['policy'] and len(evidence['original_cells'])==3
    assert evidence['original_cells'][1]['original_amount']=='-5.0'
    assert evidence['original_cells'][0]['normalization_difference']=='-0.005'
    assert evidence['features'][0]['benchmark_difference']=='0.01'


def test_repeated_execution(tmp_path):
    m,c=feature_input(tmp_path);first=build_monetary_features(m,c)
    repeat=build_monetary_features(m,c|{'run_id':str(uuid4()),'owner_token':str(uuid4()),'attempt':2})
    assert first['asset_version']==repeat['asset_version'] and first['outputs']==repeat['outputs']
    assert first['snapshot_id']==repeat['snapshot_id']


def test_changed_input_version(tmp_path):
    m,c=feature_input(tmp_path);first=build_monetary_features(m,c)
    m['policy'],m['policy_evidence']=approved(tmp_path,version='fictional-money-v2')
    m,c=repin(m,c);second=build_monetary_features(m,c)
    assert first['asset_version']!=second['asset_version'] and first['snapshot_id']!=second['snapshot_id']
    m['policy']['payer']='changed-context'
    blocked=build_monetary_features(m,c)
    assert blocked['status']=='blocked' and blocked['qualified_observed_exposure'] is None


def test_partial_failure_is_visible(tmp_path):
    m,c=feature_input(tmp_path)
    artifact_path(m['policy_evidence']['approval']).unlink()
    result=build_monetary_features(m,c)
    assert result['status']=='blocked' and result['outputs']==[] and result['benchmark_difference'] is None
    artifact_path(m['facts']).unlink()
    with pytest.raises(IntegrityFailure):build_monetary_features(m,c)


def test_run_pins_and_cohort_cannot_be_replaced(tmp_path):
    m,c=feature_input(tmp_path)
    with pytest.raises(ValueError):build_monetary_features(m,c|{'snapshot_id':'e'*64})
    wrong=deepcopy(m);wrong['quality_policy']['scope']['dataset']='ndc'
    with pytest.raises(ValueError):build_monetary_features(wrong,c)
    wrong=deepcopy(m);wrong['qualification']['policy_hash']='e'*64
    with pytest.raises(ValueError):build_monetary_features(wrong,c)


def test_no_default_benchmark_is_invented(tmp_path):
    m,c=feature_input(tmp_path)
    m['policy'],m['policy_evidence']=approved(tmp_path,comparison={'method':'exposure_only','unit_rate':None,'rate_basis':None})
    m,c=repin(m,c);result=build_monetary_features(m,c)
    assert result['status']=='available' and result['qualified_observed_exposure']=='15.01'
    assert result['benchmark_amount'] is None and result['benchmark_difference'] is None


def rewrite(m,c,tmp_path,mutate):
    import hashlib
    import pyarrow as pa
    import pyarrow.parquet as pq
    from fiscal_sentry.storage.artifacts import commit_artifact
    from fiscal_sentry.quality.ledger import build_ledger
    rows=pq.read_table(artifact_path(m['facts'])).to_pylist();mutate(rows)
    stage=tmp_path/'changed.parquet';pq.write_table(pa.Table.from_pylist(rows),stage)
    m['facts']=commit_artifact(stage,tmp_path/'objects',hashlib.sha256(stage.read_bytes()).hexdigest())
    m['ledger']=build_ledger(rows,'monetary_comparison',m['quality_policy'])
    return repin(m,c)


@pytest.mark.parametrize('change',[{'comparable_units':None},{'comparable_units':'NaN'},{'state':None},{'hcpcs':'A0002'}, {'amount_semantics_status':'unknown'},{'released_lines':-1}])
def test_unavailable_comparability_or_empty_population_is_not_zero(tmp_path,change):
    m,c=feature_input(tmp_path)
    m,c=rewrite(m,c,tmp_path,lambda rows:rows[0].update(change) if 'released_lines' not in change else [r.update(change) for r in rows])
    result=build_monetary_features(m,c)
    assert result['status']=='blocked' and result['qualified_observed_exposure'] is None and result['outputs']==[]


def test_normalized_amount_cannot_replace_an_original(tmp_path):
    from decimal import Decimal
    m,c=feature_input(tmp_path)
    m,c=rewrite(m,c,tmp_path,lambda rows:rows[0].update(amount_decimal=Decimal('0.00')))
    with pytest.raises(IntegrityFailure):build_monetary_features(m,c)


def test_individual_group_overflow_is_blocked_even_when_total_fits(tmp_path):
    from decimal import Decimal
    from datetime import date
    m,c=feature_input(tmp_path)
    m['policy'],m['policy_evidence']=approved(tmp_path,comparison={'method':'exposure_only','unit_rate':None,'rate_basis':None})
    def change(rows):
        for i,row in enumerate(rows):
            row.update(source_amount_raw=6e35 if i<2 else -6e35,amount_decimal=Decimal('6e35') if i<2 else Decimal('-6e35'),released_lines=21)
        rows[1]['service_month']=date(2024,1,1);rows[1]['servicing_npi_raw']='1999999984';rows[1]['servicing_npi']='1999999984'
    m,c=rewrite(m,c,tmp_path,change)
    result=build_monetary_features(m,c)
    assert result['status']=='blocked' and 'decimal_overflow' in result['reasons']


def test_runtime_budget_change_does_not_mutate_semantic_artifacts(tmp_path):
    m,c=feature_input(tmp_path);first=build_monetary_features(m,c)
    second=build_monetary_features(m,c|{'resource_limits':c['resource_limits']|{'memory_mb':128}})
    assert first['asset_version']==second['asset_version'] and first['outputs']==second['outputs']


def test_high_precision_units_do_not_round_twice_at_a_cent_boundary(tmp_path):
    m,c=feature_input(tmp_path)
    m,c=rewrite(m,c,tmp_path,lambda rows:rows[0].update(comparable_units='0.0024'+'9'*100))
    result=build_monetary_features(m,c)
    assert result['benchmark_amount']=='4.00'
    evidence=json.loads(artifact_path(result['outputs'][1]).read_bytes())
    assert evidence['features'][0]['benchmark_amount']=='0.00'


@pytest.mark.parametrize('phase',['replay','calculation','publication'])
def test_deadline_cannot_expire_and_still_publish_completion(tmp_path,monkeypatch,phase):
    import fiscal_sentry.features.monetary as module
    from fiscal_sentry.contracts.errors import CapabilityBlocked
    m,c=feature_input(tmp_path);clock=[0.]
    monkeypatch.setattr(module,'monotonic',lambda:clock[0])
    if phase=='replay':
        original=module.build_ledger
        def replay(*args,**kwargs):
            result=original(*args,**kwargs);clock[0]=31.;return result
        monkeypatch.setattr(module,'build_ledger',replay)
    elif phase=='calculation':
        original=module.amount
        def calculate(*args,**kwargs):
            result=original(*args,**kwargs);clock[0]=31.;return result
        monkeypatch.setattr(module,'amount',calculate)
    else:
        original=module.commit_artifact
        def publish(*args,**kwargs):
            result=original(*args,**kwargs);clock[0]=31.;return result
        monkeypatch.setattr(module,'commit_artifact',publish)
    with pytest.raises(CapabilityBlocked):build_monetary_features(m,c)


def test_json_staging_cannot_exceed_declared_spill_budget(tmp_path):
    from fiscal_sentry.contracts.errors import CapabilityBlocked
    m,c=feature_input(tmp_path)
    m['policy'],m['policy_evidence']=approved(tmp_path,source_interpretation='fictional-'+('x'*400000))
    m,c=repin(m,c);c['resource_limits']['spill_mb']=1
    with pytest.raises(CapabilityBlocked):build_monetary_features(m,c)


def test_unbounded_unit_exponent_is_explicitly_unavailable(tmp_path):
    m,c=feature_input(tmp_path)
    m,c=rewrite(m,c,tmp_path,lambda rows:rows[0].update(comparable_units='1e-1000000'))
    result=build_monetary_features(m,c)
    assert result['status']=='blocked' and 'comparable_units_precision_unsupported' in result['reasons']
