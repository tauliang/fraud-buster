from fraud_scout.investigations.assessment import assess_group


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


def test_credible_cluster_requires_two_qualifying_members_and_distinct_review(monkeypatch):
    import time,jwt
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    key=Ed25519PrivateKey.generate()
    monkeypatch.setenv('FRAUD_SCOUT_REVIEW_PUBLIC_KEY',key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode())
    facts=[dict(npi=n,authoritative=True,match_basis='exact_npi',kind='exclusion',start='2020-01-01',end=None,known_at='2020-01-01',program='Medicaid',roles=['billing','servicing'],fact_id=n,waiver=False,history_coverage='qualified_historical_intervals') for n in ('a','b')]
    rows=[dict(reviewer_id=who,event_id=who+n,case_id='case',event_hash='a'*64,reviewed_at='2026-01-01',member_npi=n,
               mechanism='documented excluded activity',benign_checks=['waiver checked','role checked'],source_observation_ids=['row'],fact_ids=[n],disposition='supported_concern',central_mechanism=True) for n in ('a','b') for who in ('first','second')]
    def sign(records,community='group'):
        return {'token':jwt.encode(dict(iss='fraud-scout-review-events',aud='investigation-assessment',iat=int(time.time()),exp=int(time.time())+60,community_id=community,reviews=records),key,algorithm='EdDSA')}
    assert assess_group(group(),graph(),stable(),facts,sign(rows),'2026-10-20')['status']=='credible_cluster'
    assert assess_group(group(),graph(),stable(),facts,sign(rows,'other'),'2026-10-20')['status']=='provisional'
    assert assess_group(group(),graph(),stable(),facts,{'token':'bad'},'2026-10-20')['status']=='provisional'
    same=[r|{'reviewer_id':'one'} for r in rows]
    assert assess_group(group(),graph(),stable(),facts,sign(same),'2026-10-20')['status']=='provisional'
    assert assess_group(group(),graph(),stable(),facts,sign([r|{'benign_checks':[]} for r in rows]),'2026-10-20')['status']=='provisional'
    withdrawals=[r|dict(disposition='benign',fact_ids=[],sequence=2) for r in rows if r['reviewer_id']=='second']
    assert assess_group(group(),graph(),stable(),facts,sign(rows+withdrawals),'2026-10-20')['status']=='provisional'


def test_case_program_role_family_and_partial_month_cannot_corroborate(monkeypatch):
    import fraud_scout.investigations.assessment as module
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
    import fraud_scout.investigations.assessment as module
    records=[dict(member_npi=n,reviewer_id=who,fact_ids=[n],central_mechanism=True,disposition='supported_concern') for n in ('a','b') for who in ('one','two')]
    monkeypatch.setattr(module,'authenticated_reviews',lambda *args:records)
    facts=[dict(npi=n,authoritative=True,match_basis='exact_npi',kind='exclusion',start='2020-01-01',end=None,known_at='2026-01-01',program='Medicaid',roles=['billing','servicing'],fact_id=n,waiver=False,history_coverage='current_active_snapshot') for n in ('a','b')]
    result=module.assess_group(group(),graph(),stable(),facts,{},'2026-10-20')
    assert result['affected_members']==['a','b'] and result['corroborated_members']==[]
    assert result['status']=='provisional'
