"""Synthetic fixtures: assertions cannot rewrite source semantics or qualify uploads."""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from fraud_buster.cases.assessments import record_provider_assessment, material_assessments

D='d'*64; B='b'*64; S='a'*64

def case():
    return dict(version=3,provider_refs=[dict(dossier_id=D,bundle_id=B,subject=dict(npi='1851726731',role='billing',program='Medicaid',code='U0003'),window=dict(start_month='2021-11',end_month='2022-07'),bundle=dict(calculation=dict(baseline_months=['2021-11','2021-12','2022-01','2022-02','2022-03','2022-04'],baseline_counts=[1]*6,scoring_months=['2022-05','2022-06','2022-07'],scoring_counts=[10,11,12])))],supplements=[dict(supplement_id=S,title='NY action and later national context',qualification='provisional',effective_start='2022-10-31',effective_end=None,known_at=None,observed_at='2026-12-11',retrieved_at='2026-12-11',applicability_scope=dict(npi='1851726731',provider_role='provider',program='Medicare',state='NY',service=None,observation_start='2022-11-01',observation_end='2023-05-31'),conflicts=['Payer state unavailable'])])

def assessment(**changes):
    return dict(dossier_id=D,mechanism='Investigate activity in relation to a dated action',mechanism_type='action_applicability',observed_facts=[dict(text='Released lines grew',kind='source_observation',evidence_ids=[B])],interpretation='National activity alone does not establish payable status',explanation_checks=[dict(explanation='Contractor transition',result='unknown',rationale='Records unavailable',evidence_ids=[])],context_evidence_ids=[S],reconciliation_rationale='Keep later context separate from the original trigger',outcome='supported_concern',unresolved_questions=['Which payer and adjudication?'],requested_records=['Original adjudication records'],supplemental_metrics=[],**changes)


def test_infinity_unknowns_and_later_context_do_not_rewrite_primary_trigger():
    c=case();before=deepcopy(c['provider_refs']);record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment())
    a=c['provider_assessments'][0];r=a['reconciliation']
    assert a['outcome']=='unresolved' and a['requested_outcome']=='supported_concern'
    assert {'source_payer_state_unknown','source_adjudication_unknown','qualified_reference_unavailable'}<=set(a['gap_reasons'])
    assert r['source_payer_state'] is None and r['source_adjudication']=='unknown' and r['qualified_reference_status']=='unavailable'
    assert [m['relation'] for m in r['contexts'][0]['scoring_month_action_comparisons']]==['before_action']*3
    assert r['contexts'][0]['observation_relation']=='outside_primary_window'
    assert r['contexts'][0]['scope_checks']['program']=='mismatch'
    assert r['contexts'][0]['scope_checks']['state']=='unknown'
    assert r['contexts'][0]['known_at'] is None and c['provider_refs']==before
    assert {m['knowledge_status'] for m in r['contexts'][0]['scoring_month_action_comparisons']}=={'unknown'}
    assert a['suggested_disposition']=='insufficient_evidence' and a['fraud_conclusion']=='not_established'
    assert 'disposition' not in c


def test_baseline_only_supplement_overlaps_the_complete_pinned_dossier_window():
    c=case();original=deepcopy(c['provider_refs'])
    c['supplements'][0]['applicability_scope'].update(observation_start='2021-12-01',observation_end='2022-02-28')
    record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment())
    context=c['provider_assessments'][0]['reconciliation']['contexts'][0]
    assert context['observation_relation']=='overlaps_primary_window'
    assert context['dossier_window']==dict(start_month='2021-11',end_month='2022-07')
    assert [m['month'] for m in context['scoring_month_action_comparisons']]==['2022-05','2022-06','2022-07']
    assert {m['relation'] for m in context['scoring_month_action_comparisons']}=={'before_action'}
    assert 'primary_months' not in context and c['provider_refs']==original


def test_t1021_counts_are_lines_and_ratios_remain_provisional_supplement_context():
    c=case();p=assessment();p.update(mechanism_type='reporting_pattern',supplemental_metrics=[dict(label='Within-cell intensity',value='2.50',unit='released_lines_per_beneficiary_source_cell',supplement_id=S)])
    record_provider_assessment(c,SimpleNamespace(sub='analyst'),p);a=c['provider_assessments'][0]
    assert a['source_measurement']['unit']=='released_lines' and a['source_measurement']['service_units']=='unknown'
    assert a['source_measurement']['beneficiary_ratio_status']=='unavailable'
    assert a['supplemental_metrics'][0]['qualification']=='provisional' and a['supplemental_metrics'][0]['assertion_status']=='analyst_transcribed'
    assert a['monetary_conclusion']=='unqualified' and a['source_measurement']['monthly_counts'][-1]==dict(month='2022-07',released_lines=12)


def test_growth_ratio_has_a_separate_dimensionless_unit():
    c=case();p=assessment();p['supplemental_metrics']=[dict(label='Reported growth ratio',value='6.155',unit='dimensionless_ratio',supplement_id=S)]
    record_provider_assessment(c,SimpleNamespace(sub='analyst'),p)
    metric=c['provider_assessments'][0]['supplemental_metrics'][0]
    assert metric['unit']=='dimensionless_ratio' and metric['qualification']=='provisional'
    assert c['provider_assessments'][0]['source_measurement']['beneficiary_ratio_status']=='unavailable'


def test_documented_contractor_explanation_and_data_defect_do_not_close_case():
    for outcome,disposition in [('explained','no_issue'),('data_defect','data_defect'),('unresolved','insufficient_evidence'),('supported_concern','further_review')]:
        c=case();p=assessment();p.update(mechanism_type='reporting_pattern',outcome=outcome,unresolved_questions=[],explanation_checks=[dict(explanation='Contractor transition',result='supports' if outcome=='explained' else 'does_not_explain',rationale='Cited documented transition',evidence_ids=[S])])
        record_provider_assessment(c,SimpleNamespace(sub='analyst'),p)
        assert c['provider_assessments'][0]['outcome']==outcome and c['provider_assessments'][0]['suggested_disposition']==disposition
        assert c['provider_assessments'][0]['observed_facts'][0]['kind']=='source_observation'
        assert 'state' not in c


@pytest.mark.parametrize('change',[
    dict(dossier_id='e'*64),dict(observed_facts=[dict(text='Wrong case',kind='source_observation',evidence_ids=['0'*64])]),
    dict(observed_facts=[dict(text='Upload is not source fact',kind='source_observation',evidence_ids=[S])]),
    dict(observed_facts=[dict(text='Not a supplement',kind='supplement_context',evidence_ids=[B])]),
    dict(context_evidence_ids=[B]),dict(context_evidence_ids=[S,S]),
    dict(explanation_checks=[dict(explanation='Contractor',result='supports',rationale='No citation',evidence_ids=[])]),
    dict(outcome='explained'),dict(mechanism=' '),dict(unresolved_questions=[' ']),
    dict(supplemental_metrics=[dict(label='Invented native denominator',value='2.5',unit='released_lines_per_beneficiary_source_cell',supplement_id=B)]),
    dict(supplemental_metrics=[dict(label='Bad',value='NaN',unit='released_lines',supplement_id=S)]),dict(qualified=True),
])
def test_invalid_or_unlinked_assessment_is_atomic(change):
    c=case();before=deepcopy(c);p=assessment();p.update(change)
    with pytest.raises(ValueError):record_provider_assessment(c,SimpleNamespace(sub='analyst'),p)
    assert c==before


@pytest.mark.parametrize('field,value',[('effective_start','2022-02-30'),('effective_end','2022-01-01'),('known_at','yesterday'),('observed_at','2022-13-01')])
def test_invalid_pinned_context_dates_rejected(field,value):
    c=case();c['supplements'][0][field]=value
    with pytest.raises(ValueError):record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment())


def test_temporal_boundary_reinstatement_unknown_and_no_context():
    c=case();s=c['supplements'][0];s.update(effective_start='2022-06-15',effective_end='2022-06-20',known_at='2022-06-17')
    s['applicability_scope'].update(program='Medicaid',provider_role='billing',state=None,service='U0003',observation_start='2022-05-01',observation_end='2022-07-31')
    record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment());r=c['provider_assessments'][0]['reconciliation']['contexts'][0]
    assert [m['relation'] for m in r['scoring_month_action_comparisons']]==['before_action','boundary_ambiguity','after_effective_end']
    assert r['observation_relation']=='overlaps_primary_window' and r['scope_checks']['service']=='matched'
    assert [m['knowledge_status'] for m in r['scoring_month_action_comparisons']]==['later_known_context','known_by_month_end','known_by_month_end']
    c=case();c['supplements'][0]['effective_start']=None
    record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment());assert c['provider_assessments'][0]['reconciliation']['contexts'][0]['scoring_month_action_comparisons'][0]['relation']=='unknown'
    c=case();p=assessment();p.update(context_evidence_ids=[]);record_provider_assessment(c,SimpleNamespace(sub='analyst'),p)
    assert c['provider_assessments'][0]['reconciliation']['status']=='unknown'
    assert material_assessments({})=={} and material_assessments(c)['provider_assessments']==c['provider_assessments']


@pytest.mark.parametrize('change',[
    dict(observed_facts=[dict(text='Duplicate',kind='analyst_assertion',evidence_ids=[B,B])]),
    dict(explanation_checks=[dict(explanation='Other case',result='does_not_explain',rationale='Not attached',evidence_ids=['0'*64])]),
])
def test_duplicate_and_cross_case_citations_are_rejected(change):
    c=case();p=assessment();p.update(change)
    with pytest.raises(ValueError):record_provider_assessment(c,SimpleNamespace(sub='analyst'),p)


def test_unknown_observation_interval_and_full_effective_overlap_remain_context():
    c=case();s=c['supplements'][0];s.update(effective_start='2022-01-01',effective_end='9999-12-31',known_at='20221211')
    with pytest.raises(ValueError):record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment())
    s['known_at']='2022-01-01';s['applicability_scope'].update(observation_start=None,observation_end=None)
    record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment());r=c['provider_assessments'][0]['reconciliation']['contexts'][0]
    assert r['observation_relation']=='unknown' and {m['relation'] for m in r['scoring_month_action_comparisons']}=={'effective_overlap'}
    c=case();c['supplements'][0]['applicability_scope'].update(observation_start=None,observation_end='2023-05-01')
    with pytest.raises(ValueError):record_provider_assessment(c,SimpleNamespace(sub='analyst'),assessment())
