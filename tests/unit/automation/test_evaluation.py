"""Synthetic exercises never amount to an investigator pilot."""
from copy import deepcopy
from uuid import UUID

import pytest

from fraud_buster.automation import evaluation as study
from fraud_buster.contracts.errors import IntegrityFailure

SCOPE = dict(dataset='public',cohort='new',program='Medicaid',provider_role='billing')


def at(month):
    return f'2025-{month:02d}-15T10:00:00+00:00'


def fixture():
    plan = dict(source_version='receipt-3', rule_version='R001', candidate_version='alternative-v2',
                study_id='new-pilot',classification='synthetic',training_end='2023-01-31',
                training_groups=['old'], enrollment_start='2024-01-01',enrollment_end='2024-12-31',
                baseline_cutoff=at(2), followup_cutoff=at(6), minimum_per_stratum=2,
                minimum_per_subgroup=2, minimum_matched=8, reference_share=0.4, scopes=[SCOPE])
    rows, manual, findings, assisted = [],[],[],[]
    for i in range(8):
        key = str(UUID(int=i+1))
        group = ('flagged','borderline','model_only','unflagged')[i%4]
        row = dict(case_id=key,round_id=str(UUID(int=20+i)),question_id='volume',
                   identity_group='g'+str(i),subgroup='A' if i<4 else 'B',
                   window_start='2024-02-01',window_end='2024-10-31',stratum=group,
                   current=group=='flagged',candidate=i in (2,4,6),probability=0.5,match_id='m'+str(i))
        rows.append(row)
        timing=dict(case_id=key,match_id=row['match_id'],measured_at=at(1),routine_minutes=40,
                    exception_minutes=5,correction_minutes=5)
        manual.append(timing)
        assisted.append(timing|dict(measured_at=at(3),routine_minutes=2))
        finding=dict(classification='synthetic',case_id=key,round_id=row['round_id'],question_id='volume',
                     authority='payer',source_record='record'+str(i),finding_id='id'+str(i),version='first',
                     scope=SCOPE,effective_start='2024-01-01',effective_end='2024-12-31',
                     available_at=at(3),outcome='explained' if i in (1,4,5) else 'independently_supported')
        findings.append(dict(finding=finding,received_at=at(4),actor='independent'))
    return plan,rows,manual,findings,assisted


def test_immutable_replay_handles_delayed_corrections_and_adverse_subgroup():
    p,r,m,f,a=fixture()
    frozen=study.freeze(p,r,m)
    before=deepcopy(frozen)
    f.append(f[0]|dict(received_at=at(7),finding=f[0]['finding']|dict(
        outcome='explained', version='second',supersedes='first',source_record='edited')))
    report=study.evaluate(frozen,f,a)
    assert report['outcomes']['independently_supported']==5
    assert report['current']['known_false_positives']==1
    assert report['controls']['missed']==2
    assert report['candidate']['supported']>report['current']['supported']
    assert report['subgroups']['A']['additional_misses']==1
    assert report['candidate']['precision']['interval_95']
    assert report['effort']['status']=='insufficient_evidence'
    assert report['effort']['reduction'] is None
    assert not report['can_promote'] and 'subgroup_harm' in report['reasons']
    assert report['recommendation']=='hold' and before==frozen
    assert report==study.evaluate(frozen,f[:-1],a)
    assert report['drift']['current_share']==0.25
    assert report['median_delay_days']>0
    assert 'record0' not in str(report)
    frozen['sample'][0]['candidate']=True
    with pytest.raises(IntegrityFailure):
        study.evaluate(frozen,f,a)


def test_measured_time_requires_matched_arms_quality_and_governance():
    p,r,m,f,a=fixture()
    p.update(classification='investigator')
    for event in f:
        event['finding']['classification']='investigator'
    r[0]['candidate']=True
    frozen=study.freeze(p,r,m)
    report=study.evaluate(frozen,f,a)
    assert report['recommendation']=='submit_for_review' and not report['can_promote']
    assert report['effort']['reduction']==pytest.approx(.76)
    assert report['effort']['exception_minutes']==40 and report['effort']['correction_minutes']==40
    assert report['candidate']['concerns_per_hour']>report['current']['concerns_per_hour']
    assert report['effort']['interval_95']==pytest.approx([.76,.76])
    assert not study.evaluate(frozen,[],[])['effort']['reduction']
    assert 'incomplete_followup' in study.evaluate(frozen,f[:-1],a)['reasons']
    f[-1]['finding']['outcome']='unresolved'
    f[-2]['finding']['outcome']='data_defect'
    assert study.evaluate(frozen,f,a)['outcomes']['unresolved']==1


@pytest.mark.parametrize('edit', [
    dict(identity_group='g1'),dict(identity_group='old'),dict(probability=0),
    dict(window_start='2022-12-01'),dict(window_end='2025-02-28'),dict(stratum='unknown'),
    dict(current=False), dict(candidate='yes'),dict(match_id='m1')])
def test_reject_leakage_and_unweighted_or_unmatched_sampling(edit):
    p,r,m,_,_=fixture()
    r[0].update(edit)
    with pytest.raises(ValueError):
        study.freeze(p,r,m)


def test_timing_and_independent_authority_are_not_inferred():
    p,r,m,f,a=fixture()
    frozen=study.freeze(p,r,m)
    with pytest.raises(ValueError):
        study.freeze(p,r,[m[0]|dict(measured_at=at(3))])
    with pytest.raises(ValueError):
        study.evaluate(frozen,f,[a[0]|dict(match_id='m1')])
    with pytest.raises(ValueError):
        study.evaluate(frozen,f,[m[0]])
    with pytest.raises(ValueError):
        study.evaluate(frozen,f,[a[0],a[0]])
    for edit in [dict(authority='reviewer'),dict(outcome='fraud'),dict(scope=SCOPE|dict(dataset='other')),
                 dict(case_id=str(UUID(int=55))),dict(question_id='other'),dict(effective_end='2024-01-02')]:
        with pytest.raises(ValueError):
            study.evaluate(frozen,[f[0]|dict(finding=f[0]['finding']|edit)],a)


def test_missing_controls_incomplete_samples_and_exclusions_are_explicit():
    p,r,m,f,a=fixture()
    r[-1]['excluded']='historical_showcase'
    frozen=study.freeze(p,r,m[:-1])
    report=study.evaluate(frozen,f[:-1],a[:-1])
    assert report['excluded']==1 and 'sparse_stratum' in report['reasons']
    empty=study.evaluate(study.freeze(p,[],[]),[],[])
    assert empty['controls']['missed'] is None and empty['coverage']['rate'] is None
    assert 'sparse_stratum' in empty['reasons'] and empty['current']['concerns_per_hour'] is None
