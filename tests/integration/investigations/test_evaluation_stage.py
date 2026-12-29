import pytest

from test_model_runner import synthetic_features
from fraud_buster.investigations.model_runner import fit_score_population
from fraud_buster.investigations.evaluation import evaluate_campaign
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.io import load_json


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
    from fraud_buster.storage.mounts import artifact_path
    from fraud_buster.investigations.io import store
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
    from fraud_buster.investigations.io import store_json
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
    from fraud_buster.storage.mounts import artifact_path
    from fraud_buster.investigations.io import store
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


@pytest.fixture
def related_review_campaign(investigation_env, monkeypatch):
    from pathlib import Path
    from time import time

    import jwt
    import pyarrow as pa
    import pyarrow.parquet as pq
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.investigations.features import build_investigation_features
    from fraud_buster.investigations.io import store, store_json
    from fraud_buster.investigations.protocol import freeze_protocol
    from fraud_buster.investigations.references import qualify_references
    from test_references import install_synthetic_curator, organization_record, organization_spec

    e = investigation_env
    settings = e['settings']
    a, b, c = '1234567893', '1000000004', '1999999984'
    install_synthetic_curator(e, monkeypatch)
    organization = organization_spec(e, [organization_record(e, a, b)])
    cfg = e['protocol']['payload']['config']
    protocol = freeze_protocol(cfg | {'references': [*cfg['references'], organization]}, settings)
    references = qualify_references(protocol, settings)
    qualifier = qualify_population(protocol, settings)
    ancestry = build_investigation_features(qualifier, references, protocol, settings)
    month = '2022-01'
    rows = [dict(billing_npi=npi, hcpcs='A0001', family='test_family', service_month=month,
                 observation_id=f'fixture-{npi}', eligibility='evaluable', anomaly_percentile=1.0 - i/10)
            for i, npi in enumerate((a, b, c))]

    def parquet(name, data):
        path = Path(settings['build_root']) / name
        pq.write_table(pa.Table.from_pylist(data), path)
        return store(path, settings['artifact_root'])

    scored_rows = parquet('evaluation-rows.parquet', rows)
    baseline = parquet('evaluation-rules.parquet', [rows[0] | {'minimum_ratio': 2.0}])
    payload = ancestry['payload'] | {'feature_partitions': [scored_rows], 'rule_candidates': [baseline]}
    features = make_manifest('features', protocol, payload, inputs=ancestry['input_ids'],
                             artifacts=[ancestry['artifacts'][0], *[a for items in payload.values() for a in items]])
    scores = make_manifest('scores', protocol, dict(model_artifacts=[], score_partitions=[scored_rows], selection=[]))
    cluster = store_json(dict(scope=dict(family='test_family', service_month=month), members=[a, b, c]), settings)
    assessments = make_manifest('assessments', protocol, dict(clusters=[cluster], member_assessments=[]))
    initial = load_json(evaluate_campaign(features, scores, assessments, references, None, protocol, settings)['payload']['metrics'][0])

    reviewer_key = Ed25519PrivateKey.generate()
    monkeypatch.setenv('FRAUD_BUSTER_REVIEW_PUBLIC_KEY', reviewer_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode())

    def evaluate(specs, *, reverse=False, reviewers_by_member=None):
        member_reviewers = reviewers_by_member or {}
        reviews = [dict(member_npi=member, identity_group=claimed_group, identity_group_basis='signed-review-claim',
                        channel=channel, stratum='top', reviewer_id=reviewer, disposition=disposition,
                        review_seconds=15, independent_corroboration=True, event_id=f'{channel}-{member}-{reviewer}',
                        case_id='fictional-case', event_hash='a'*64, reviewed_at='2026-01-01',
                        source_observation_ids=[f'fixture-{member}'], benign_checks=['fixture control reviewed'],
                        mechanism='synthetic review evidence', fact_ids=['fictional-fact'],
                        selection_reason='model_only' if channel == 'model' else 'deterministic_concern')
                   for channel, member, claimed_group, disposition in specs
                   for reviewer in member_reviewers.get(member, ('one', 'two'))]
        now = int(time())
        signed = dict(iss='fraud-buster-review-events', aud='investigation-assessment', community_id='campaign',
                      selection_hash=initial['selection_hash'], iat=now, exp=now+60,
                      reviews=reviews[::-1] if reverse else reviews)
        token = {'token': jwt.encode(signed, reviewer_key, algorithm='EdDSA')}
        result = evaluate_campaign(features, scores, assessments, references, token, protocol, settings)
        metrics = load_json(result['payload']['metrics'][0])
        assert metrics['selection'] == initial['selection']
        assert metrics['selection_hash'] == initial['selection_hash']
        return metrics

    group = load_json(references['payload']['identity_facts'][-1])['groups'][0]['group_id']
    return a, b, c, group, evaluate


def test_related_baseline_lead_prevents_incremental_model_only_concern(related_review_campaign):
    a, b, _, _, evaluate = related_review_campaign
    result = evaluate([('baseline', a, a, 'supported_concern'), ('model', b, b, 'supported_concern')])
    assert result['additional_model_only_concerns'] == []
    assert 'no_incremental_supported_model_only_lead' in result['reasons']


def test_related_reviews_in_one_channel_count_as_one_entity(related_review_campaign):
    a, b, _, group, evaluate = related_review_campaign
    result = evaluate([('model', a, a, 'supported_concern'), ('model', b, 'stale-review-group', 'supported_concern')])
    assert result['additional_model_only_concerns'] == [group]
    strata = result['strata']['model:top']
    assert strata['selected_entities'] == strata['reviewed_entities'] == strata['supported_concerns'] == 1
    assert strata['review_seconds'] == 60


def test_unqualified_review_cannot_claim_a_verified_group(related_review_campaign):
    a, _, c, group, evaluate = related_review_campaign
    result = evaluate([('model', a, group, 'supported_concern'), ('model', c, group, 'supported_concern'),
                       ('model', 'outside-frozen-selection', group, 'benign')])
    assert result['additional_model_only_concerns'] == sorted([group, c])
    assert result['strata']['model:top']['selected_entities'] == 2


def test_conflicting_related_member_dispositions_survive_regardless_of_order(related_review_campaign):
    a, b, _, group, evaluate = related_review_campaign
    reviews = [('model', a, group, 'supported_concern'), ('model', b, group, 'benign')]
    forward = evaluate(reviews)
    reverse = evaluate(reviews, reverse=True)
    assert forward == reverse
    assert forward['additional_model_only_concerns'] == []
    assert forward['reviewer_disagreements'] == 1
    strata = forward['strata']['model:top']
    assert strata['selected_entities'] == 1
    assert strata['reviewed_entities'] == strata['supported_concerns'] == 0
    assert strata['review_seconds'] == 60


@pytest.mark.parametrize('a_reviewers', [('one',), ('one', 'two')])
def test_each_related_member_requires_its_own_reviewer_quorum(related_review_campaign, a_reviewers):
    a, b, _, group, evaluate = related_review_campaign
    result = evaluate([('model', a, group, 'supported_concern'), ('model', b, group, 'supported_concern')],
                      reviewers_by_member={a: a_reviewers, b: ('two',)})
    assert result['additional_model_only_concerns'] == []
    strata = result['strata']['model:top']
    assert strata['selected_entities'] == 1
    assert strata['reviewed_entities'] == strata['supported_concerns'] == 0
    assert strata['review_seconds'] == 15 * (len(a_reviewers) + 1)
