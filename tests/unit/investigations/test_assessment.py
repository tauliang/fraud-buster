import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from fraud_buster.investigations.assessment import assess_group


def group():return dict(community_id='group',members=['a','b','c'],scope=dict(service_month='2022-03',family='A'))
def graph():return dict(directed_edges=[dict(source_npi='a',target_npi='b',edge_type='observed_role_cooccurrence'),dict(source_npi='b',target_npi='c',edge_type='observed_role_cooccurrence')])
def stable():return dict(stable=True,persistent_months=3,parameter_stability=1.,hub_removed_largest_component=1)


def test_dense_group_without_independent_conduct_evidence_is_not_credible():
    result=assess_group(group(),graph(),stable(),[],None,'2026-10-20')
    assert result['status']=='provisional'
    assert 'independent_member_corroboration_missing' in result['reasons']
    assert result['affected_members']==[]


def test_one_excluded_member_does_not_taint_neighbors():
    facts=[dict(npi='a',authoritative=True,match_basis='exact_npi',kind='exclusion',start='2020-01-01',end=None,known_at='2020-01-01',program='Medicaid',roles=['billing'],fact_id='fact',waiver=False)]
    result=assess_group(group(),graph(),stable(),facts,None,'2026-10-20')
    assert result['status']=='provisional'
    assert result['affected_members']==['a']
    assert result['contextual_members']==['b','c']
    assert result['corroborated_members']==[]


def test_similarity_or_shared_address_does_not_supply_connectivity():
    g=graph();g['directed_edges']=[r|dict(edge_type='shared_address') for r in g['directed_edges']]
    result=assess_group(group(),g,stable(),[],None,'2026-10-20')
    assert 'relevant_observed_connectivity_missing' in result['reasons']


def test_distinct_authenticated_review_and_benign_checks_are_required():
    # Self-asserted reviewer IDs or booleans cannot qualify a cluster.
    reviews=dict(verified=True,reviewers=['one','two'],members=['a','b'],benign_checked=True)
    result=assess_group(group(),graph(),stable(),[],reviews,'2026-10-20')
    assert result['status']!='credible_cluster'
    assert 'authenticated_independent_review_missing' in result['reasons']


def test_future_or_reinstated_action_cannot_corroborate_prior_period():
    facts=[dict(npi='a',authoritative=True,match_basis='exact_npi',kind='exclusion',start='2023-01-01',end=None,known_at='2023-01-01',program='Medicaid',roles=['billing'],fact_id='future',waiver=False),
           dict(npi='b',authoritative=True,match_basis='exact_npi',kind='exclusion',start='2020-01-01',end='2022-03-01',known_at='2020-01-01',program='Medicaid',roles=['servicing'],fact_id='reinstated',waiver=False)]
    assert assess_group(group(),graph(),stable(),facts,None,'2026-10-20')['affected_members']==[]


@pytest.fixture
def sign_reviews(monkeypatch):
    key = Ed25519PrivateKey.generate()
    monkeypatch.setenv(
        'FRAUD_BUSTER_REVIEW_PUBLIC_KEY',
        key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode(),
    )

    def sign(records, community='group'):
        now = int(time.time())
        payload = dict(iss='fraud-buster-review-events', aud='investigation-assessment', iat=now,
                       exp=now + 60, community_id=community, reviews=records)
        return {'token': jwt.encode(payload, key, algorithm='EdDSA')}

    return sign


def supported_review_rows(*members):
    return [
        dict(reviewer_id=who, event_id=who+npi, case_id='case', event_hash='a'*64, reviewed_at='2026-01-01',
             member_npi=npi, mechanism='documented excluded activity', benign_checks=['waiver checked', 'role checked'],
             source_observation_ids=['row'], fact_ids=[npi], disposition='supported_concern', central_mechanism=True)
        for npi in members for who in ('first', 'second')
    ]


def qualified_exclusion(npi, roles):
    return dict(npi=npi, authoritative=True, match_basis='exact_npi', kind='exclusion', start='2020-01-01',
                end=None, known_at='2020-01-01', program='Medicaid', roles=roles, fact_id=npi, waiver=False,
                history_coverage='qualified_historical_intervals')


def test_isolated_billing_seed_can_be_corroborated_by_signed_reviews(sign_reviews):
    isolated_group = group() | dict(members=['a'])
    isolated_graph = dict(seeds=['a'], directed_edges=[])
    facts = [qualified_exclusion('a', ['billing']), qualified_exclusion('a', ['servicing']) | dict(fact_id='wrong-role')]
    reviews = sign_reviews(supported_review_rows('a'))

    result = assess_group(isolated_group, isolated_graph, stable(), facts, reviews, '2026-10-20')

    assert result['status'] == 'corroborated_concern'
    assert result['member_fact_ids'] == {'a': ['a']}
    assert result['corroborated_members'] == ['a']
    assert 'fewer_than_three_distinct_npis' in result['reasons']
    assert 'independent_member_corroboration_missing' in result['reasons']


def test_isolated_billing_seed_with_no_reviews_remains_provisional():
    result = assess_group(group() | dict(members=['a']), dict(seeds=['a'], directed_edges=[]), stable(),
                          [qualified_exclusion('a', ['billing'])], None, '2026-10-20')

    assert result['member_fact_ids'] == {'a': ['a']}
    assert result['corroborated_members'] == []
    assert result['status'] == 'provisional'


def test_disconnected_seeds_do_not_corroborate_servicing_only_neighbors(sign_reviews):
    disconnected_group = group() | dict(members=['a', 'b', 'c', 'd'])
    disconnected_graph = dict(seeds=['a', 'b'], directed_edges=[
        dict(source_npi='c', target_npi='d', edge_type='observed_role_cooccurrence'),
    ])
    facts = [qualified_exclusion(npi, ['billing']) for npi in ('a', 'b', 'd')]
    reviews = sign_reviews(supported_review_rows('a', 'b', 'd'))

    result = assess_group(disconnected_group, disconnected_graph, stable(), facts, reviews, '2026-10-20')

    assert result['status'] == 'corroborated_concern'
    assert result['corroborated_members'] == ['a', 'b']
    assert result['member_fact_ids'] == {'a': ['a'], 'b': ['b']}
    assert 'relevant_observed_connectivity_missing' in result['reasons']


def test_credible_cluster_requires_two_qualifying_members_and_distinct_review(sign_reviews):
    facts = [qualified_exclusion(npi, ['billing', 'servicing']) for npi in ('a', 'b')]
    rows = supported_review_rows('a', 'b')
    assert assess_group(group(),graph(),stable(),facts,sign_reviews(rows),'2026-10-20')['status']=='credible_cluster'
    assert assess_group(group(),graph(),stable(),facts,sign_reviews(rows,'other'),'2026-10-20')['status']=='provisional'
    assert assess_group(group(),graph(),stable(),facts,{'token':'bad'},'2026-10-20')['status']=='provisional'
    same=[r|{'reviewer_id':'one'} for r in rows]
    assert assess_group(group(),graph(),stable(),facts,sign_reviews(same),'2026-10-20')['status']=='provisional'
    assert assess_group(group(),graph(),stable(),facts,sign_reviews([r|{'benign_checks':[]} for r in rows]),'2026-10-20')['status']=='provisional'
    withdrawals=[r|dict(disposition='benign',fact_ids=[],sequence=2) for r in rows if r['reviewer_id']=='second']
    assert assess_group(group(),graph(),stable(),facts,sign_reviews(rows+withdrawals),'2026-10-20')['status']=='provisional'


def test_case_program_role_family_and_partial_month_cannot_corroborate(monkeypatch):
    import fraud_buster.investigations.assessment as module
    rows=[dict(member_npi=n,reviewer_id=who,fact_ids=[n],central_mechanism=True,disposition='supported_concern') for n in ('a','b') for who in ('one','two')]
    monkeypatch.setattr(module,'authenticated_reviews',lambda *a:rows)
    facts=[dict(npi=n,case_key=n,eligible=True,known_at='2022-01-01',conduct_start='2022-03-31',conduct_end='2022-03-31',program='Medicare',roles=['prescribing'],families=['A']) for n in ('a','b')]
    assert module.assess_group(group(),graph(),stable(),facts,{},'2026-10-20')['status']=='provisional'
    valid=[f|dict(program='Medicaid',roles=['billing','servicing'],conduct_start='2022-03-01',conduct_end='2022-03-31') for f in facts]
    assert module.assess_group(group(),graph(),stable(),valid,{},'2026-10-20')['status']=='credible_cluster'
    assert module.assess_group(group(),graph(),stable(),[f|dict(families=['other']) for f in valid],{},'2026-10-20')['status']=='provisional'
    rows.extend([r|dict(disposition='benign',sequence=2) for r in rows if r['reviewer_id']=='two'])
    assert module.assess_group(group(),graph(),stable(),valid,{},'2026-10-20')['status']=='provisional'


def test_current_exclusion_snapshot_is_context_not_historical_corroboration(monkeypatch):
    import fraud_buster.investigations.assessment as module
    records=[dict(member_npi=n,reviewer_id=who,fact_ids=[n],central_mechanism=True,disposition='supported_concern') for n in ('a','b') for who in ('one','two')]
    monkeypatch.setattr(module,'authenticated_reviews',lambda *args:records)
    facts=[dict(npi=n,authoritative=True,match_basis='exact_npi',kind='exclusion',start='2020-01-01',end=None,known_at='2026-01-01',program='Medicaid',roles=['billing','servicing'],fact_id=n,waiver=False,history_coverage='current_active_snapshot') for n in ('a','b')]
    result=module.assess_group(group(),graph(),stable(),facts,{},'2026-10-20')
    assert result['affected_members']==['a','b'] and result['corroborated_members']==[]
    assert result['status']=='provisional'
