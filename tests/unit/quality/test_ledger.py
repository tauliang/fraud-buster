"""Catch overlapping exclusions, silent deduplication and invented identity."""
from datetime import date

import pytest

from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.quality.ledger import build_ledger

REVISION = 'a'*64
POLICY = {'version': 'fixture-v1', 'scope': {'dataset':'hcpcs', 'program':'Medicaid',
    'provider_role':'billing', 'revision_ids':[REVISION], 'cohort':'fictional'},
    'minimum_lines': 11, 'minimum_beneficiaries': 11, 'suppression_basis': 'synthetic-methodology'}


def row(index, **changes):
    return {'source_revision_id':REVISION, 'row_group':0, 'row_in_group':index, 'physical_ordinal':index,
        'source_row_id':canonical_id('source_row', {'revision_id':REVISION,'row_group':0,'row_in_group':index}),
        'policy_hash':'b'*64, 'dataset':'hcpcs','program':'Medicaid',
        'billing_npi_raw':'1234567893','billing_npi':'1234567893',
        'servicing_npi_raw':'1234567893','servicing_npi':'1234567893',
        'hcpcs':f'A{index:04}', 'service_month':date(2024,1,1), 'released_lines':21,
        'beneficiaries':11,'amount_decimal':None,'amount_status':'nonfinite','flags':['source_amount:nonfinite']} | changes


def test_primary_exclusions_reconcile():
    rows = [row(0,service_month=None,released_lines=None,billing_npi_raw=' '), row(1),
            row(2,hcpcs='A0009'),row(3,hcpcs='A0009')]
    ledger = build_ledger(rows,'count_history',POLICY)
    assert ledger['input_rows'] == 4
    assert ledger['selected_rows'] == 1
    assert ledger['primary_exclusions'] == {'invalid_period':1,'unresolved_duplicate_grain':2}
    assert ledger['input_rows'] == ledger['selected_rows'] + sum(ledger['primary_exclusions'].values())
    assert ledger['duplicate_grain_resolved'] is False
    assert ledger['overlapping_flags']['invalid_count'] == 1
    assert ledger['overlapping_flags']['unusable_identity'] == 1
    assert ledger['duplicate_groups'][0]['rows'] == 2
    assert ledger['row_sets']['unresolved_duplicate_grain']['rows'] == 2


def test_exact_precedence_and_no_silent_deduplication():
    rows = [row(0,flags=['structural_failure'],service_month=None),
            row(1,released_lines=-1,billing_npi_raw='0000000000'),
            row(2,billing_npi_raw='1234567890',hcpcs='bad'),row(3,hcpcs='bad')]
    ledger=build_ledger(rows,'count_history',POLICY)
    assert ledger['primary_exclusions'] == {'structural_failure':1,'invalid_count':1,'unusable_identity':1,'unsupported_code':1}
    assert ledger['retained_rows'] == 3
    assert ledger['structurally_rejected_rows'] == 1
    assert ledger['checks']['structural'] == 'failed'
    assert ledger['result'] == 'failed'


@pytest.mark.parametrize('changes', [{'released_lines':None},{'released_lines':True},{'released_lines':10},
    {'beneficiaries':10},{'beneficiaries':22},{'released_lines':2**63}])
def test_counts_and_suppression_never_impute_zero(changes):
    ledger=build_ledger([row(0,**changes)],'count_history',POLICY)
    assert ledger['selected_rows'] == 0
    assert ledger['primary_exclusions'] == {'invalid_count':1}
    assert ledger['checks']['counts'] == 'failed'


def test_distinct_identifier_categories():
    values=[None,' ','0000000000','123','1234567890',' 1234567893 ','1234567893']
    ledger=build_ledger([row(i,billing_npi_raw=value) for i,value in enumerate(values)],'count_history',POLICY)
    assert ledger['identifier_profiles']['billing_npi']['rows'] == {
        'missing':2,'placeholder':1,'malformed':1,'check_digit_failed':1,'structurally_valid':2}
    assert ledger['identifier_profiles']['billing_npi']['distinct']['structurally_valid'] == 1
    assert ledger['selected_rows'] == 2


def test_identifier_cache_does_not_coerce_numeric_identifiers():
    ledger=build_ledger([row(0),row(1,billing_npi_raw=1234567893)],'count_history',POLICY)
    assert ledger['identifier_profiles']['billing_npi']['rows']['malformed'] == 1
    assert ledger['selected_rows'] == 1


def test_suppression_violation_fails_its_check():
    ledger=build_ledger([row(0,beneficiaries=10)],'count_history',POLICY)
    assert ledger['checks']['suppression'] == 'failed'
    assert ledger['flag_row_sets']['suppression_violation']['rows'] == 1


def test_enrollment_repetitions_are_preserved():
    policy=POLICY | {'scope':POLICY['scope'] | {'dataset':'enrollment','provider_role':'provider'}}
    rows=[row(i,dataset='enrollment',npi_raw='1234567893',program='Medicaid',interval_status='unsupported') for i in range(2)]
    ledger=build_ledger(rows,'reference_context',policy)
    assert ledger['input_rows'] == ledger['selected_rows'] == 2
    assert ledger['duplicate_groups'] == []
    assert ledger['duplicate_grain_resolved'] is True


def test_scope_and_provenance():
    ledger=build_ledger([row(0)],'count_history',POLICY)
    assert ledger['scope'] == POLICY['scope']
    assert ledger['normalization_policy_hashes'] == ['b'*64]
    assert ledger['row_sets']['selected']['locators'][0]['source_row_id'] == row(0)['source_row_id']
    assert ledger == build_ledger([row(0)],'count_history',POLICY)
    other=build_ledger([row(0)],'count_history',POLICY | {'version':'fixture-v2'})
    assert other['ledger_id'] != ledger['ledger_id']


@pytest.mark.parametrize('changes', [{'source_revision_id':'c'*64},{'source_row_id':'c'*64}, {'row_group':-1}, {'dataset':'ndc'}])
def test_invalid_or_missing_input(changes):
    with pytest.raises(ValueError):
        build_ledger([row(0,**changes)],'count_history',POLICY)


def test_repeated_physical_locator_is_a_contract_failure():
    with pytest.raises(ValueError):
        build_ledger([row(0),row(0)],'count_history',POLICY)


def test_unknown_policy_and_capability_are_rejected():
    with pytest.raises(ValueError):
        build_ledger([row(0)],'count_history',POLICY | {'deduplicate':True})
    with pytest.raises(ValueError):
        build_ledger([row(0)],'invented',POLICY)


def test_population_limit_fails_without_a_partial_success():
    with pytest.raises(ValueError):
        build_ledger([row(0),row(1)],'count_history',POLICY | {'max_rows':1})


def test_missing_suppression_methodology_is_not_evaluated():
    ledger=build_ledger([row(0)],'count_history',{k:v for k,v in POLICY.items() if not k.startswith('minimum_') and k!='suppression_basis'})
    assert ledger['checks']['suppression'] == 'not_evaluated'


def test_money_uncertainty_has_its_own_population():
    ledger=build_ledger([row(0)],'monetary_comparison',POLICY)
    assert ledger['selected_rows'] == 0
    assert ledger['primary_exclusions'] == {'unresolved_amount_semantics':1}
    assert ledger['checks']['amount_semantics'] == 'not_evaluated'


def test_failed_upstream_checks_stay_failed():
    ledger=build_ledger([row(0)],'count_history',POLICY | {'upstream_checks':{'schema':'failed'}})
    assert ledger['checks']['upstream:schema'] == 'failed'
    assert ledger['result'] == 'failed'
