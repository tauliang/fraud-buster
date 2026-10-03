"""R002 is dated reconciliation context, never an improper-payment estimate."""
import json
from pathlib import Path
from copy import deepcopy
import pytest
from fiscal_sentry.detection.registry import resolve_rule,validate_rule
from fiscal_sentry.detection.status import evaluate_status
from fiscal_sentry.references.temporal import match_month
from fiscal_sentry.references.adapters import interpret_reference,resolve_policy
from fiscal_sentry.contracts.identity import canonical_id


def inputs(action='2026-01-01',conflict=False):
    policy=json.loads(Path('config/status-mappings/synthetic.v1.json').read_text())
    subject={'npi':'1234567893','role':'billing','program':'Medicaid','dataset':'hcpcs','cohort':'fictional','revision_ids':['a'*64],'state':None}
    refs=[]
    rows=[('action',{'enrollment_id':'fictional','reason':'Synthetic revocation','raw_effective_date':action,'raw_bar_expiration':'2026-12-31'})] if action else []
    if conflict:rows=[('enrollment',{'status_code':code,'status_description':description,'raw_start':'2020-01-01','raw_end':'2020-12-31'}) for code,description in [('A','Synthetic active'),('I','Synthetic inactive')]]
    for i,(kind,row) in enumerate(rows):
        revision=('b' if kind=='enrollment' else 'c')*64
        row=row|{'npi':subject['npi'],'state':'NY','source_revision_id':revision,'row_group':0,'row_in_group':i,'physical_ordinal':i,'source_row_id':canonical_id('source_row',{'revision_id':revision,'row_group':0,'row_in_group':i})}
        refs.append(interpret_reference(kind,row,{'observed':'2026-03-02','cohort':'fictional'},policy))
    match=match_month(subject,'2020-02',refs,policy)
    rule=resolve_rule('R002',{'implementation_commit':'d'*40,'reference_policy_hash':resolve_policy(policy)[1],
      'categories':['conflicting_status','contemporaneous_action','boundary_ambiguity'],
      'selection_reviewer':'fictional-reviewer','selection_evidence':'synthetic category acceptance'})
    return match,rule


def test_absence_and_later_action_do_not_allege_improper_payment():
    no_public_match,rule=inputs(action=None)
    assert evaluate_status(no_public_match,rule)['candidate'] is None
    later_action_only,rule=inputs()
    result=evaluate_status(later_action_only,rule)
    assert result['candidate'] is None
    assert result['history_completeness']=='unknown'
    assert 'loss' not in result and 'improper_payment' not in result


def test_repeated_execution():
    match,rule=inputs(conflict=True)
    first=evaluate_status(match,rule)
    assert first==evaluate_status(deepcopy(match),deepcopy(rule))
    assert first['outcome']=='completed_with_signals'
    assert first['candidate']['categories']==['conflicting_status']
    assert len(first['candidate']['matching_locators'])==2
    assert first['candidate']['scope']['program']=='Medicaid'
    assert validate_rule(rule)==rule


def test_changed_input_version():
    match,rule=inputs(conflict=True);first=evaluate_status(match,rule)
    config=deepcopy(rule['config']);config['selection_evidence']='changed reviewed category interpretation'
    newer=resolve_rule('R002',config)
    assert evaluate_status(match,newer)['candidate']['signal_id']!=first['candidate']['signal_id']
    config['reference_policy_hash']='e'*64
    result=evaluate_status(match,resolve_rule('R002',config))
    assert result['outcome']=='blocked' and result['candidate'] is None and result['counts'] is None


def test_partial_failure_is_visible():
    match,rule=inputs(conflict=True)
    with pytest.raises(ValueError):evaluate_status(match|{'match_id':'e'*64},rule)
    with pytest.raises(ValueError):evaluate_status(match,rule|{'config_hash':'e'*64})
    config=deepcopy(rule['config']);config['selection_reviewer']=None;config['selection_evidence']=None
    result=evaluate_status(match,resolve_rule('R002',config))
    assert result['outcome']=='blocked' and result['counts'] is None


def test_boundary_program_scope_and_category_selection():
    match,rule=inputs(action='2020-02-15');result=evaluate_status(match,rule)
    assert result['candidate']['categories']==['contemporaneous_action','boundary_ambiguity']
    assert result['program_scope_status']=='cross_program_context'
    assert result['temporal_status']=='boundary_ambiguity'
    assert result['candidate']['exhibits'][0]['source_dates']['observed']=='2026-03-02'
    config=deepcopy(rule['config']);config['categories']=['conflicting_status']
    assert evaluate_status(match,resolve_rule('R002',config))['candidate'] is None
    with pytest.raises(ValueError):resolve_rule('R002',config|{'categories':['absence']})
    with pytest.raises(ValueError):resolve_rule('R002',config|{'categories':['conflicting_status','conflicting_status']})


@pytest.mark.parametrize('altered',[{'status_description':'Unmapped'}, {'raw_start':'1900-01-01'}, {'raw_end':'2019-01-01'}])
def test_mixed_valid_and_uninterpretable_references_are_not_clean(altered):
    match,rule=inputs(action=None)
    policy=json.loads(Path('config/status-mappings/synthetic.v1.json').read_text())
    refs=[]
    for i,changes in enumerate([{},altered]):
        row={'npi':'1234567893','state':'NY','status_code':'A','status_description':'Synthetic active',
          'raw_start':'2020-01-01','raw_end':'2020-12-31','source_revision_id':'b'*64,
          'row_group':0,'row_in_group':i,'physical_ordinal':i,
          'source_row_id':canonical_id('source_row',{'revision_id':'b'*64,'row_group':0,'row_in_group':i})}|changes
        refs.append(interpret_reference('enrollment',row,{'cohort':'fictional','observed':'2026-03-02'},policy))
    mixed=match_month(match['subject'],'2020-02',refs,policy)
    assert mixed['temporal_status']=='insufficient_history'
    assert len(mixed['matching_locators'])==1 and len(mixed['exhibits'])==2
    result=evaluate_status(mixed,rule)
    assert result['outcome']=='not_evaluable' and result['candidate'] is None and result['counts'] is None
    assert result['reasons']==['insufficient_history']
