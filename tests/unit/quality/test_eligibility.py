"""Catch cross-capability reuse, filter bypasses and missing evidence."""
from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib

import pytest

from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.eligibility import evaluate_capability
from fiscal_sentry.storage.artifacts import commit_artifact

SCOPE={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':['a'*64],'cohort':'fictional'}
QUALITY={'version':'quality-v1','scope':SCOPE,'minimum_lines':11,'minimum_beneficiaries':11,'suppression_basis':'synthetic-methodology'}
POLICY={'version':'decision-v1','expected_scope':SCOPE}


def metrics(capability='count_history', *, extra_row=None, **changes):
    row={'source_revision_id':'a'*64,'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':0}),
        'row_group':0,'row_in_group':0,'physical_ordinal':0,'policy_hash':'b'*64,'dataset':'hcpcs','program':'Medicaid',
        'billing_npi_raw':'1234567893','billing_npi':'1234567893','servicing_npi_raw':'1234567893','servicing_npi':'1234567893',
        'hcpcs':'A0001','service_month':date(2024,1,1),'released_lines':21,'beneficiaries':11,
        'amount_status':'nonfinite','flags':[]} | changes
    rows=[row]
    if extra_row is not None:
        second=row | extra_row | {'row_in_group':1,'physical_ordinal':1,'hcpcs':'A0002',
            'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':1})}
        rows.append(second)
    return {'ledger':build_ledger(rows,capability,QUALITY),'reference_status':'unknown'}


def test_amount_uncertainty_does_not_block_counts():
    data=metrics()
    assert evaluate_capability('count_history',data,POLICY)['status']=='available'
    assert evaluate_capability('monetary_comparison',data,POLICY)['status']=='blocked'


def test_failed_suppression_blocks_even_a_nonempty_qualified_subset():
    data=metrics(extra_row={'beneficiaries':10})
    assert data['ledger']['selected_rows']==1
    assert data['ledger']['checks']['suppression']=='failed'
    result=evaluate_capability('count_history',data,POLICY)
    assert result['status']=='blocked'
    assert 'source_suppression_check_failed' in result['reasons']


def test_structural_failure_blocks_every_capability():
    data=metrics(flags=['structural_failure'])
    result=evaluate_capability('count_history',data,POLICY)
    assert result['status']=='blocked'
    assert 'structural_check_failed' in result['reasons']


def test_unknown_reference_matches_are_exploratory():
    data=metrics('reference_context')
    result=evaluate_capability('reference_context',data,POLICY)
    assert result['status']=='exploratory'
    assert 'unknown_reference_history' in result['reasons']
    assert result['scope']==SCOPE
    assert evaluate_capability('reference_context',data | {'reference_status':'unavailable'},POLICY)['status']=='blocked'


def test_unavailable_approved_policy_blocks_money():
    data=metrics('monetary_comparison',amount_status='valid',amount_semantics_status='qualified')
    result=evaluate_capability('monetary_comparison',data,POLICY)
    assert result['status']=='blocked'
    assert 'approved_policy_unavailable' in result['reasons']


def approval(tmp_path):
    root=tmp_path/'evidence'; root.mkdir()
    source=tmp_path/'review.txt'; source.write_text('fictional source methodology and review')
    evidence=commit_artifact(source,root,hashlib.sha256(source.read_bytes()).hexdigest())
    return {'reviewer':'fictional-reviewer','justification':'synthetic qualification test',
        'scope_hash':canonical_id('quality_scope',SCOPE),'policy_version':'decision-v1',
        'expires_at':datetime(2025,1,1,tzinfo=timezone.utc), 'source_interpretation':'synthetic source units',
        'adjustment_treatment':'retain signed adjustments','code_cohort_scope':'fictional HCPCS cohort',
        'denominator':'released original cells','unresolved_value_handling':'explicit exclusions', 'evidence':evidence}


def test_reviewed_money_policy_requires_matching_readable_evidence(tmp_path):
    data=metrics('monetary_comparison',amount_status='valid',amount_semantics_status='qualified')
    policy=POLICY | {'approval':approval(tmp_path),'as_of':datetime(2024,1,1,tzinfo=timezone.utc)}
    assert evaluate_capability('monetary_comparison',data,policy)['status']=='available'
    policy['approval']['scope_hash']='c'*64
    assert 'approval_scope_mismatch' in evaluate_capability('monetary_comparison',data,policy)['reasons']


def test_expired_approval_is_blocked(tmp_path):
    policy=POLICY | {'approval':approval(tmp_path),'as_of':datetime(2025,1,1,tzinfo=timezone.utc)}
    result=evaluate_capability('monetary_comparison',metrics('monetary_comparison',amount_status='valid',amount_semantics_status='qualified'),policy)
    assert result['status']=='blocked'
    assert 'approval_expired' in result['reasons']


def test_cohort_filter_cannot_bypass_gates():
    with pytest.raises(ValueError):
        evaluate_capability('monetary_comparison',metrics(),POLICY | {'cohort_filter':'hide bad amounts'})
    changed=POLICY | {'expected_scope':SCOPE | {'cohort':'smaller-filter'}}
    assert 'scope_mismatch' in evaluate_capability('count_history',metrics(),changed)['reasons']


def test_repeated_execution():
    data=metrics(); before=deepcopy(data)
    a=evaluate_capability('count_history',data,POLICY)
    assert a==evaluate_capability('count_history',data,POLICY)
    a['coverage']['input_rows']=99
    assert data==before


def test_changed_input_version():
    a=evaluate_capability('count_history',metrics(),POLICY)
    b=evaluate_capability('count_history',metrics(),POLICY | {'version':'decision-v2'})
    assert a['decision_id']!=b['decision_id']
    assert a['policy_hash']!=b['policy_hash']


def test_partial_failure_is_visible(tmp_path):
    approved=approval(tmp_path)
    from pathlib import Path
    from urllib.parse import urlsplit
    Path(urlsplit(approved['evidence']['uri']).path).unlink()
    policy=POLICY | {'approval':approved,'as_of':datetime(2024,1,1,tzinfo=timezone.utc)}
    result=evaluate_capability('monetary_comparison',metrics('monetary_comparison',amount_status='valid',amount_semantics_status='qualified'),policy)
    assert result['status']=='blocked'
    assert 'approval_evidence_unavailable' in result['reasons']


def test_tampered_population_is_rejected():
    data=metrics(); data['ledger']['selected_rows']=10
    with pytest.raises(ValueError):
        evaluate_capability('count_history',data,POLICY)


@pytest.mark.parametrize('fault', ['scope','negative_count','conservation','rowset_hash','rowset_scope','incomplete'])
def test_invalid_producer_population_is_rejected_even_with_a_new_hash(fault):
    data=metrics(); ledger=data['ledger']
    if fault=='scope':
        ledger['root_scope_hash']='d'*64
    elif fault=='negative_count':
        ledger['selected_rows']=-1
    elif fault=='conservation':
        ledger['input_rows']=2
    elif fault=='rowset_hash':
        ledger['row_sets']['selected']['sha256']='d'*64
    elif fault=='rowset_scope':
        manifest=ledger['row_sets']['selected']
        manifest['locators'][0]['source_revision_id']='d'*64
        manifest['sha256']=canonical_id('source_row_set',{k:v for k,v in manifest.items() if k!='sha256'})
    else:
        ledger['row_sets']={}
    ledger['ledger_id']=canonical_id('quality_ledger',{k:v for k,v in ledger.items() if k!='ledger_id'})
    with pytest.raises(ValueError):
        evaluate_capability('count_history',data,POLICY)


def test_approval_version_and_time_are_required(tmp_path):
    reviewed=approval(tmp_path)
    data=metrics('monetary_comparison',amount_status='valid',amount_semantics_status='qualified')
    policy=POLICY | {'approval':reviewed,'version':'decision-v2'}
    reasons=evaluate_capability('monetary_comparison',data,policy)['reasons']
    assert set(reasons)>={'approval_version_mismatch','approval_time_unavailable'}


def test_missing_metrics_and_unknown_capabilities_are_rejected():
    with pytest.raises(ValueError):
        evaluate_capability('invented',metrics(),POLICY)
    with pytest.raises(ValueError):
        evaluate_capability('count_history',{},POLICY)
