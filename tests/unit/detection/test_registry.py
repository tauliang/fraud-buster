"""R01: parameter identity and immutable rule requirements."""
from copy import deepcopy
import pytest
from fiscal_sentry.detection.registry import resolve_rule, validate_rule

CONFIG={'implementation_commit':'c'*40}


def test_config_changes_identity_and_rejects_unknown_fields():
    a=resolve_rule('R001',CONFIG)
    b=resolve_rule('R001',CONFIG | {'minimum_lines':101})
    assert a['config_hash']!=b['config_hash']
    with pytest.raises(ValueError):
        resolve_rule('R001',{'unknown_threshold':1})


@pytest.mark.parametrize('config',[{}, {'implementation_commit':'wrong'},
    CONFIG | {'minimum_lines':-1}, CONFIG | {'minimum_lines':True},
    CONFIG | {'ratio_multiplier':4.0}, CONFIG | {'ratio_multiplier':'0'},
    CONFIG | {'baseline_months':5},CONFIG | {'scoring_months':4},
    CONFIG | {'missingness_behavior':'fill_zero'},CONFIG | {'required_capabilities':[]},
    CONFIG | {'required_capabilities':['monetary_comparison']},CONFIG | {'feature_contract':'other'},
    CONFIG | {'subject_role':'servicing'},CONFIG | {'display_decimal_places':13}])
def test_invalid_or_missing_input(config):
    with pytest.raises(ValueError):
        resolve_rule('R001',config)


def test_scope_and_provenance():
    result=resolve_rule('R001',CONFIG)
    assert result['implementation_commit']=='c'*40
    assert result['subject_role']=='billing'
    assert result['dataset']=='hcpcs'
    assert result['required_capabilities']==['count_history']
    assert result['evaluation_unit']=='subject/code/end-month'
    assert result['feature_contract']=='hcpcs-monthly-v1'
    assert result['missingness_behavior']=='all_nine_calendar_months_required'
    assert result['config']['baseline_months']==6 and result['config']['scoring_months']==3


def test_equivalent_decimal_config_and_detached_results():
    a=resolve_rule('R001',CONFIG | {'ratio_multiplier':'4.000'})
    b=resolve_rule('R001',CONFIG)
    assert a==b
    a['config']['minimum_lines']=1
    assert resolve_rule('R001',CONFIG)==b


def test_unknown_rule_and_tampered_contract():
    with pytest.raises(ValueError):
        resolve_rule('R999',CONFIG)
    rule=resolve_rule('R001',CONFIG)
    bad=deepcopy(rule)
    bad['config']['minimum_lines']=1
    with pytest.raises(ValueError):
        validate_rule(bad)
    bad=deepcopy(rule)
    del bad['config']
    with pytest.raises(ValueError):
        validate_rule(bad)
