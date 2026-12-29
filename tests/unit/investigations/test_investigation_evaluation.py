from fraud_buster.investigations.evaluation import promotion_gate


def cases():return [dict(npi=str(i),identity_group=str(i),split='test',eligible=True,observable=True,known_at='2020-01-01') for i in range(5)]
def records():
    return [dict(member_npi=f'{channel}{i}',identity_group=f'{channel}{i}',channel=channel,stratum='top',reviewer_id=who,
                 disposition='supported_concern',selection_reason='model_only' if channel=='model' else 'deterministic_concern',
                 review_seconds=30,data_defect=False,independent_corroboration=True)
            for channel in ('baseline','model') for i in range(20) for who in ('one','two')]


def test_training_cases_and_related_entities_cannot_leak_into_heldout_benchmark():
    result=promotion_gate(cases()+[cases()[0]|{'split':'development'}],records())
    assert result['status']=='shadow'
    assert 'benchmark_entity_leakage' in result['reasons']


def test_unreviewed_controls_are_not_negative_labels():
    result=promotion_gate(cases(),[])
    assert result['population_precision'] is None and result['population_recall'] is None
    assert result['strata']=={}


def test_promotion_requires_incremental_corroboration_and_no_lower_yield():
    assert promotion_gate(cases(),records())['status']=='pilot'
    no_increment=[r|{'selection_reason':'deterministic_concern'} for r in records()]
    assert 'no_incremental_supported_model_only_lead' in promotion_gate(cases(),no_increment)['reasons']
    lower=[r|{'disposition':'unresolved'} if r['channel']=='model' and r['member_npi']=='model1' else r for r in records()]
    assert promotion_gate(cases(),lower)['status']=='shadow'


def test_insufficient_benchmark_or_reviews_keeps_model_shadow():
    assert 'insufficient_heldout_benchmark' in promotion_gate(cases()[:4],records())['reasons']
    assert 'incomplete_comparable_review_budget' in promotion_gate(cases(),records()[:-1])['reasons']
    missing=[r|{'independent_corroboration':False} for r in records()]
    assert promotion_gate(cases(),missing)['status']=='shadow'


def test_latest_review_still_supersedes_earlier_decision_for_same_member():
    current = [row | {'reviewed_at': '2026-01-01'} for row in records() if row['member_npi'] == 'model0']
    older = current[0] | {'reviewed_at': '2025-01-01', 'disposition': 'benign'}
    result = promotion_gate(cases(), [*current, older])
    assert result['reviewer_disagreements'] == 0
    assert result['additional_model_only_concerns'] == ['model0']
    assert result['strata']['model:top']['review_seconds'] == 60
