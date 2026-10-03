from copy import deepcopy
import pytest
from monetary_fixture import approved,SCOPE
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.quality.monetary_policy import qualify_monetary_policy


def test_trimming_extremes_alone_cannot_qualify_money(tmp_path):
    policy,evidence=approved(tmp_path,adjustment_treatment='trim_extremes')
    assert qualify_monetary_policy(policy,evidence)['status']=='blocked'
    policy,evidence=approved(tmp_path,service_context=None)
    assert qualify_monetary_policy(policy,evidence)['status']=='blocked'


def test_invalid_or_missing_input(tmp_path):
    with pytest.raises(ValueError):qualify_monetary_policy({}, {})
    policy,evidence=approved(tmp_path)
    result=qualify_monetary_policy(policy,{})
    assert result['status']=='blocked' and 'approval_unavailable' in result['reasons']
    with pytest.raises(ValueError):qualify_monetary_policy(policy|{'scope':SCOPE|{'program':'Medicare'}},evidence)
    with pytest.raises(ValueError):qualify_monetary_policy(policy|{'comparison':{'method':'approved_unit_rate','unit_rate':'NaN','rate_basis':'fictional'}},evidence)


@pytest.mark.parametrize('missing',['source_interpretation','units','payer','state','service_context','currency','code','denominator','comparison'])
def test_missing_required_comparability_stays_blocked(tmp_path,missing):
    policy,evidence=approved(tmp_path,**{missing:None})
    result=qualify_monetary_policy(policy,evidence)
    assert result['status']=='blocked' and result['approved_version'] is None


def test_scope_and_provenance(tmp_path):
    policy,evidence=approved(tmp_path)
    result=qualify_monetary_policy(policy,evidence)
    assert result['status']=='available' and result['scope']==SCOPE and result['activation']=='fixture'
    assert result['approved_version']=='fictional-money-v1' and result['evidence']==evidence
    changed=policy|{'scope':SCOPE|{'cohort':'different'}}
    assert 'approval_mismatch' in qualify_monetary_policy(changed,evidence)['reasons']
    assert result==qualify_monetary_policy(policy,evidence)


def test_approval_cannot_be_reused_after_policy_change_or_expiration(tmp_path):
    policy,evidence=approved(tmp_path)
    first=qualify_monetary_policy(policy,evidence)
    changed=qualify_monetary_policy(policy|{'payer':'another-payer'},evidence)
    assert changed['status']=='blocked' and changed['qualification_id']!=first['qualification_id']
    assert 'approval_expired_or_not_yet_valid' in qualify_monetary_policy(policy,evidence|{'as_of':'2025-01-01T00:00:00Z'})['reasons']
    assert 'approval_time_unavailable' in qualify_monetary_policy(policy,evidence|{'as_of':None})['reasons']


def test_inaccessible_review_or_methodology_is_blocked(tmp_path):
    policy,evidence=approved(tmp_path)
    artifact_path(evidence['methodology']).unlink()
    assert 'methodology_unavailable' in qualify_monetary_policy(policy,evidence)['reasons']
    artifact_path(evidence['approval']).unlink()
    assert 'approval_unavailable' in qualify_monetary_policy(policy,evidence)['reasons']


def test_fixture_evidence_cannot_activate_live_policy(tmp_path):
    policy,evidence=approved(tmp_path,activation='live')
    result=qualify_monetary_policy(policy,evidence)
    assert result['status']=='blocked' and 'methodology_mismatch' in result['reasons']


def test_rate_needs_its_own_matching_readable_evidence(tmp_path):
    policy,evidence=approved(tmp_path)
    assert 'rate_evidence_unavailable' in qualify_monetary_policy(policy,evidence|{'rate_evidence':None})['reasons']
    assert 'rate_evidence_mismatch' in qualify_monetary_policy(policy,evidence|{'rate_evidence':evidence['methodology']})['reasons']


def test_contract_version_is_not_boolean(tmp_path):
    policy,evidence=approved(tmp_path)
    with pytest.raises(ValueError):qualify_monetary_policy(policy|{'contract_version':True},evidence)


def test_rate_precision_is_bounded_before_approval(tmp_path):
    policy,evidence=approved(tmp_path)
    policy['comparison']['unit_rate']='1e-1000000'
    with pytest.raises(ValueError):qualify_monetary_policy(policy,evidence)
