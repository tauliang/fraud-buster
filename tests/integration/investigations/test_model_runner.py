from copy import deepcopy
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.io import store,load_json
from fraud_scout.investigations.hypotheses import FEATURES
from fraud_scout.storage.mounts import artifact_path


def synthetic_features(e,future=10.0,providers=100):
    rows=[]
    for i in range(providers):
        for month in ('2020-01','2021-01','2022-01','2024-01'):
            rows.append(dict(observation_id=f'{i:05}-{month}',billing_npi=f'provider-{i}',hcpcs='A',family='family',service_month=month,
                             eligibility='evaluable',period_status='primary_2018_2023' if month<'2024' else 'preliminary_2024',
                             **{k:float(i%13+1) if month<'2021' else future for k in FEATURES}))
    path=Path(e['settings']['build_root'])/'features-fixture.parquet';pq.write_table(pa.Table.from_pylist(rows),path)
    feature=store(path,e['settings']['artifact_root'])
    empty=Path(e['settings']['build_root'])/'empty.parquet';pq.write_table(pa.table({'observation_id':pa.array([],type=pa.string())}),empty)
    return make_manifest('features',e['protocol'],dict(feature_partitions=[feature],edge_partitions=[store(empty,e['settings']['artifact_root'])],rule_candidates=[store(empty,e['settings']['artifact_root'])]))


def run(e,**kw):
    from fraud_scout.investigations.model_runner import fit_score_population
    return fit_score_population(synthetic_features(e,**kw),e['protocol'],e['settings'])


def test_future_rows_cannot_fit_transform_or_reference_distribution(investigation_env):
    e=investigation_env;a=run(e);b=run(e,future=1e9)
    assert a['state']=='complete',a
    ma=load_json(a['payload']['model_artifacts'][0]);mb=load_json(b['payload']['model_artifacts'][0])
    assert ma['models'][0]['transform_hash']==mb['models'][0]['transform_hash']
    assert ma['models'][0]['training_ids']==mb['models'][0]['training_ids']
    assert ma['models'][0]['training_rows']==100


def test_all_eligible_rows_are_scored_not_only_training_sample(investigation_env):
    e=investigation_env;e['protocol']=e['prepare'](score_batch_rows=7,seed_budget=25)
    result=run(e)
    assert result['coverage']['scored_observations']==400
    assert sum(pq.read_metadata(artifact_path(a)).num_rows for a in result['payload']['score_partitions'])==400
    from fraud_scout.investigations.selections import selection_cohorts
    selection=list(selection_cohorts(result))
    assert sum(len(s['seeds']) for s in selection)==100
    assert sum(s['unselected_observations'] for s in selection)==300
    assert all(r['selection_reason']=='model_only' for s in selection for r in s['seeds'])


def test_model_loader_refuses_untrusted_or_corrupt_artifacts(investigation_env):
    from fraud_scout.investigations.model_runner import load_trusted_model
    e=investigation_env;r=run(e);m=load_json(r['payload']['model_artifacts'][0])['models'][0]
    assert load_trusted_model(m,e['settings']) is not None
    with pytest.raises(ValueError):load_trusted_model(m,e['settings']|{'artifact_root':e['settings']['build_root']})
    artifact_path(m['artifact']).chmod(0o600)
    artifact_path(m['artifact']).write_bytes(b'corrupt')
    with pytest.raises(ValueError):load_trusted_model(m,e['settings'])
    with pytest.raises(ValueError):load_trusted_model(m|{'features':list(reversed(FEATURES))},e['settings'])


def test_training_support_shortfall_is_explicit(investigation_env):
    result=run(investigation_env,providers=99)
    assert result['state']=='complete'
    assert 'insufficient_training_support' in result['reasons']
    assert result['coverage']['scored_observations']==0
    assert result['coverage']['not_evaluable_observations']==396


def test_all_missing_optional_training_feature_retains_missingness(investigation_env):
    from fraud_scout.investigations.model_runner import fit_score_population
    e=investigation_env;f=synthetic_features(e)
    rows=pq.read_table(artifact_path(f['payload']['feature_partitions'][0])).to_pylist()
    rows=[r|{'year_ratio':None} for r in rows]
    path=Path(e['settings']['build_root'])/'missing.parquet';pq.write_table(pa.Table.from_pylist(rows),path)
    f=make_manifest('features',e['protocol'],f['payload']|dict(feature_partitions=[store(path,e['settings']['artifact_root'])]))
    result=fit_score_population(f,e['protocol'],e['settings'])
    assert result['state']=='complete' and result['coverage']['scored_observations']==400


def test_entity_and_prepandemic_sensitivity_use_separate_train_only_models(investigation_env):
    from fraud_scout.investigations.model_runner import fit_score_population
    e=investigation_env;f=synthetic_features(e,providers=200)
    rows=pq.read_table(artifact_path(f['payload']['feature_partitions'][0])).to_pylist()
    rows=[r|dict(service_month='2019-01',observation_id=r['observation_id'].replace('2020','2019')) if r['service_month']=='2020-01' else r for r in rows]
    path=Path(e['settings']['build_root'])/'sensitivity.parquet';pq.write_table(pa.Table.from_pylist(rows),path)
    f=make_manifest('features',e['protocol'],f['payload']|dict(feature_partitions=[store(path,e['settings']['artifact_root'])]))
    result=fit_score_population(f,e['protocol'],e['settings']);metadata=load_json(result['payload']['model_artifacts'][0])['models'][0]
    assert metadata['sensitivity']['prepandemic']['status']=='evaluated'
    assert metadata['sensitivity']['billing_entity_holdout']['status']=='evaluated_billing_npi_groups'
    assert metadata['sensitivity']['billing_entity_holdout']['related_organization_groups']=='unqualified'
    scored=[r for a in result['payload']['score_partitions'] for r in pq.read_table(artifact_path(a)).to_pylist()]
    assert len(scored)==800
    assert all(r['prepandemic_score'] is None and r['entity_holdout_score'] is None for r in scored if r['training_member'])
    assert any(r['entity_holdout_score'] is not None for r in scored if not r['training_member'])
    assert metadata['sensitivity']['prepandemic']['scored_observations']==600
