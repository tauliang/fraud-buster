from test_model_runner import synthetic_features
from fraud_scout.investigations.model_runner import fit_score_population
from fraud_scout.investigations.evaluation import evaluate_campaign
from fraud_scout.investigations.contracts import make_manifest
from fraud_scout.investigations.io import load_json


def test_missing_reviews_keep_real_campaign_shadow_with_frozen_workload(investigation_env):
    e=investigation_env;p=e['protocol'];f=synthetic_features(e);s=fit_score_population(f,p,e['settings'])
    a=make_manifest('assessments',p,dict(clusters=[],member_assessments=[]));r=make_manifest('references',p,dict(identity_facts=[],interval_facts=[],case_benchmark=[],family_mapping=[]))
    result=evaluate_campaign(f,s,a,r,None,p,e['settings']);metrics=load_json(result['payload']['metrics'][0])
    assert metrics['status']=='shadow'
    assert len(metrics['selection']['top'])==20 and len(metrics['selection']['controls'])==10
    assert metrics['population_precision'] is None
    assert metrics['review_availability']['unavailable_count']==40
    assert metrics['review_availability']['available_count']==0
    assert 'selected_workload_evidence_unavailable' in metrics['reasons']
    assert all(r['reason']=='no_pinned_community_in_selected_scope' for r in metrics['review_availability']['unavailable'])
    f=synthetic_features(e,providers=10);s=fit_score_population(f,p,e['settings'])
    result=evaluate_campaign(f,s,a,r,None,p,e['settings'])
    assert load_json(result['payload']['metrics'][0])['selection']['top']==[]


def test_deterministic_comparison_and_unflagged_controls_are_frozen(investigation_env):
    from pathlib import Path
    import pyarrow as pa,pyarrow.parquet as pq
    from fraud_scout.storage.mounts import artifact_path
    from fraud_scout.investigations.io import store
    e=investigation_env;p=e['protocol'];f=synthetic_features(e)
    candidates=[r|dict(hypothesis='persistent_growth') for r in pq.read_table(artifact_path(f['payload']['feature_partitions'][0])).to_pylist() if r['billing_npi']=='provider-99' and r['service_month']=='2022-01']
    path=Path(e['settings']['build_root'])/'comparison-rules.parquet';pq.write_table(pa.Table.from_pylist(candidates),path)
    f=make_manifest('features',p,f['payload']|dict(rule_candidates=[store(path,e['settings']['artifact_root'])]));s=fit_score_population(f,p,e['settings'])
    a=make_manifest('assessments',p,dict(clusters=[],member_assessments=[]));r=make_manifest('references',p,dict(identity_facts=[],interval_facts=[],case_benchmark=[],family_mapping=[]))
    result=evaluate_campaign(f,s,a,r,None,p,e['settings']);selection=load_json(result['payload']['metrics'][0])['selection']
    assert [r['billing_npi'] for r in selection['baseline_top']]==['provider-99']
    assert all(r['billing_npi']!='provider-99' for r in selection['controls'])
    assert selection['control_inclusion_probability']==10/69


def test_benchmark_observability_requires_scored_role_service_and_full_month(investigation_env):
    from fraud_scout.investigations.io import store_json
    e=investigation_env;p=e['protocol'];f=synthetic_features(e);s=fit_score_population(f,p,e['settings'])
    a=make_manifest('assessments',p,dict(clusters=[],member_assessments=[]))
    base=dict(npi='provider-99',eligible=True,split='test',conduct_start='2022-01-01',conduct_end='2022-01-31',program='Medicaid',roles=['billing'],hcpcs_codes=['A'],known_at='2026-01-01')
    cases=[base|dict(case_key='valid'),base|dict(case_key='wrong-service',hcpcs_codes=['OTHER']),base|dict(case_key='wrong-role',roles=['servicing']),
        base|dict(case_key='wrong-program',program='Medicare'),base|dict(case_key='partial-month',conduct_start='2022-01-15'),base|dict(case_key='future',known_at='2099-01-01')]
    r=make_manifest('references',p,dict(identity_facts=[],interval_facts=[],case_benchmark=[store_json(cases,e['settings'])],family_mapping=[]))
    result=evaluate_campaign(f,s,a,r,None,p,e['settings'])
    observable={r['case_key'] for r in load_json(result['payload']['metrics'][0])['benchmark_observability'] if r['observable']}
    assert observable=={'valid'}
    unsupported=make_manifest('scores',p,dict(model_artifacts=s['payload']['model_artifacts'],score_partitions=[],selection=[]))
    result=evaluate_campaign(f,unsupported,a,r,None,p,e['settings'])
    assert not any(r['observable'] for r in load_json(result['payload']['metrics'][0])['benchmark_observability'])


def test_duplicate_baseline_hypotheses_have_stable_review_hash(investigation_env):
    from pathlib import Path
    import pyarrow as pa,pyarrow.parquet as pq
    from fraud_scout.storage.mounts import artifact_path
    from fraud_scout.investigations.io import store
    e=investigation_env;p=e['protocol'];base=synthetic_features(e)
    row=next(r for r in pq.read_table(artifact_path(base['payload']['feature_partitions'][0])).to_pylist() if r['billing_npi']=='provider-99' and r['service_month']=='2022-01')
    candidates=[row|dict(hypothesis='growth',reference_fact_ids=[]),row|dict(hypothesis='exclusion',reference_fact_ids=['context'])]
    a=make_manifest('assessments',p,dict(clusters=[],member_assessments=[]));r=make_manifest('references',p,dict(identity_facts=[],interval_facts=[],case_benchmark=[],family_mapping=[]))
    metrics=[]
    for name,rows in [('forward',candidates),('reverse',candidates[::-1])]:
        path=Path(e['settings']['build_root'])/(name+'.parquet');pq.write_table(pa.Table.from_pylist(rows),path)
        f=make_manifest('features',p,base['payload']|dict(rule_candidates=[store(path,e['settings']['artifact_root'])]))
        scores=fit_score_population(f,p,e['settings']);v=evaluate_campaign(f,scores,a,r,None,p,e['settings'])
        metrics.append(load_json(v['payload']['metrics'][0]))
    assert metrics[0]['selection']==metrics[1]['selection']
    assert metrics[0]['selection_hash']==metrics[1]['selection_hash']
