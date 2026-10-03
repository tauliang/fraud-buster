"""Fictional exact status strings; no real-provider allegations."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.references.adapters import interpret_reference
from fiscal_sentry.references.temporal import match_month


def policy():
    return json.loads(Path('config/status-mappings/synthetic.v1.json').read_text())


def subject(**changes):
    return {'npi':'1234567893','role':'billing','program':'Medicaid','dataset':'hcpcs',
            'cohort':'fictional','revision_ids':['a'*64],'state':None,**changes}


def reference(kind='enrollment',index=0,**changes):
    row={'npi':'1234567893','state':'NY','raw_start':'2020-01-01','raw_end':'2020-12-31',
         'status_code':'A','status_description':'Synthetic active',
         'enrollment_id':'fictional','reason':'Synthetic revocation',
         'raw_effective_date':'2020-02-15','raw_bar_expiration':'2020-12-31',**changes}
    revision=('b' if kind=='enrollment' else 'c')*64
    locator={'source_revision_id':revision,'row_group':0,'row_in_group':index,'physical_ordinal':index,
             'source_row_id':canonical_id('source_row',{'revision_id':revision,'row_group':0,'row_in_group':index})}
    return interpret_reference(kind,row|locator,{'observed':'2026-03-02','release':'2026-03-02','extract':'2026-02-14','cohort':'fictional'},policy())


def test_overlap_cardinality_boundary_and_later_action():
    duplicate_segments=[reference(index=i) for i in range(3)]
    result=match_month(subject(),'2020-02',duplicate_segments,policy())
    assert result['source_cell_multiplier']==1
    assert result['temporal_status']=='known_overlap'
    assert len(result['matching_locators'])==3
    assert result['program_scope_status']=='activity_state_unknown'
    midmonth_action=[reference('action')]
    assert match_month(subject(),'2020-02',midmonth_action,policy())['temporal_status']=='boundary_ambiguity'
    later=reference('action',raw_effective_date='2026-01-01',raw_bar_expiration='2026-12-31')
    result=match_month(subject(),'2020-02',[later],policy())
    assert result['temporal_status']=='no_public_match' and len(result['later_context'])==1
    assert result['history_completeness']=='unknown'


def test_invalid_or_missing_input():
    with pytest.raises(ValueError):match_month(subject(),'2020-13',[],policy())
    with pytest.raises(ValueError):match_month(subject(),'9999-12',[],policy())
    with pytest.raises(ValueError):match_month(subject(),'2020-02',[{}],policy())
    assert match_month(subject(npi='0000000000'),'2020-02',[],policy())['temporal_status']=='unusable_identity'
    p=policy();p['max_reference_rows']=1
    with pytest.raises(ValueError):match_month(subject(),'2020-02',[reference(index=0),reference(index=1)],p)


def test_scope_and_provenance():
    ref=reference('action',raw_effective_date='2020-02-01')
    result=match_month(subject(),'2020-02',[ref],policy())
    assert result['scope']['provider_role']=='billing' and result['scope']['program']=='Medicaid'
    assert result['reference_scopes'][0]['program']=='Medicare'
    assert result['program_scope_status']=='cross_program_context'
    assert result['exhibits'][0]['source_dates']['observed']=='2026-03-02'
    assert result['knowledge_status']=='later_observed_reference'
    assert result['matching_locators'][0]['source_revision_id']=='c'*64
    assert match_month(subject(state='TX'),'2020-02',[reference()],policy())['temporal_status']=='no_public_match'


def test_exact_mapping_conflicts_sentinels_open_end_and_overflow():
    unknown=reference(status_description='Synthetic active but unknown')
    assert unknown['interpretation_status']=='uninterpretable'
    assert match_month(subject(),'2020-02',[unknown],policy())['temporal_status']=='insufficient_history'
    refs=[reference(),reference(index=1,status_code='I',status_description='Synthetic inactive')]
    assert match_month(subject(),'2020-02',refs,policy())['temporal_status']=='conflicting_status'
    different=reference(index=1,state='CA',status_code='I',status_description='Synthetic inactive')
    assert match_month(subject(),'2020-02',[reference(),different],policy())['temporal_status']=='known_overlap'
    assert reference(raw_end='9999-12-31')['interval_status']=='overflow'
    assert reference(raw_start='1900-01-01')['interval_status']=='sentinel'
    assert reference(raw_end=None)['interval_status']=='open_ended'
    assert reference(raw_start='2020-05-01',raw_end='2020-01-01')['interval_status']=='reversed'


def test_missing_policy_is_blocked_and_unreviewed_strings_never_activate():
    p=policy();p['reviewer']=None;p['review_evidence']=None
    ref=interpret_reference('enrollment',{'npi':'1234567893','raw_start':'2020-01-01','raw_end':None,
      'source_revision_id':'b'*64,'row_group':0,'row_in_group':0,'physical_ordinal':0,
      'source_row_id':canonical_id('source_row',{'revision_id':'b'*64,'row_group':0,'row_in_group':0})},
      {'observed':'2026-03-02','cohort':'fictional'},p)
    result=match_month(subject(),'2020-02',[ref],p)
    assert result['capability']['status']=='blocked'
    assert result['temporal_status']=='insufficient_history'
    assert match_month(subject(),'2020-02',[],policy())['temporal_status']=='no_public_match'


def test_interval_boundaries_and_duplicate_locators():
    ref=reference(raw_start='2020-02-01',raw_end='2020-02-29')
    assert ref['end_exclusive']=='2020-03-01'
    assert match_month(subject(),'2020-03',[ref],policy())['temporal_status']=='no_public_match'
    with pytest.raises(ValueError):match_month(subject(),'2020-02',[ref,deepcopy(ref)],policy())
    bad=deepcopy(ref);bad['policy_hash']='d'*64
    with pytest.raises(ValueError):match_month(subject(),'2020-02',[bad],policy())


def test_unknown_reference_state_cannot_create_a_same_state_conflict():
    refs=[reference(state=None),reference(index=1,state=None,status_code='I',status_description='Synthetic inactive')]
    result=match_month(subject(),'2020-02',refs,policy())
    assert result['temporal_status']=='known_overlap'
    assert result['program_scope_status']=='activity_state_unknown'
    assert 'conflicting_status' not in result['categories']


def test_action_dates_require_their_own_explicit_interpretation():
    p=policy();p['action_normalization']={'version':'action-unqualified-v1','end_mode':'unsupported','absent_end_open':False,'sentinel_dates':[]}
    row=reference('action')['original']
    ref=interpret_reference('action',row,{'observed':'2026-03-02','cohort':'fictional'},p)
    assert ref['interpretation_status']=='uninterpretable'


def test_invalid_policy_metadata_locator_and_scope_contracts():
    p=policy();p['enrollment_statuses'].append(p['enrollment_statuses'][0])
    with pytest.raises(ValueError):match_month(subject(),'2020-02',[],p)
    for changes in ({'fixture_only':True,'review_evidence':None},{'action_reasons':{' Synthetic revocation':'revocation'}}):
        with pytest.raises(ValueError):match_month(subject(),'2020-02',[],policy()|changes)
    row=reference()['original']
    with pytest.raises(ValueError):interpret_reference('unknown',row,{'cohort':'fictional'},policy())
    for metadata in ({'cohort':'fictional'}, {'cohort':'real','observed':'2026-03-02'}, {'cohort':'fictional','observed':'not-a-date'}, {'observed':'2026-03-02'}):
        with pytest.raises(ValueError):interpret_reference('enrollment',row,metadata,policy())
    with pytest.raises(ValueError):interpret_reference('enrollment',row|{'source_row_id':'d'*64},{'cohort':'fictional','observed':'2026-03-02'},policy())
    with pytest.raises(ValueError):match_month(subject(cohort='live'),'2020-02',[],policy())
    from fiscal_sentry.references.temporal import validate_match
    result=match_month(subject(),'2020-02',[],policy());assert validate_match(result)==result
    with pytest.raises(ValueError):validate_match(result|{'match_id':'d'*64})

def test_reference_cohort_cannot_be_mixed_with_activity():
    from copy import deepcopy
    policy=json.loads(Path('config/status-mappings/synthetic.v1.json').read_text())
    policy['fixture_only']=False
    person={'npi':'1234567893','role':'billing','program':'Medicaid','dataset':'hcpcs','cohort':'fictional','revision_ids':['a'*64],'state':None}
    row={'npi':person['npi'],'state':'NY','status_code':'A','status_description':'Synthetic active','raw_start':'2020-01-01','raw_end':'2020-12-31',
      'source_revision_id':'b'*64,'row_group':0,'row_in_group':0,'physical_ordinal':0,
      'source_row_id':canonical_id('source_row',{'revision_id':'b'*64,'row_group':0,'row_in_group':0})}
    ref=interpret_reference('enrollment',row,{'cohort':'other','observed':'2026-03-02'},policy)
    with pytest.raises(ValueError):match_month(person,'2020-02',[ref],policy)
