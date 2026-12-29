"""No finding from an absent record, a mapping defect or a same-day service."""
import pytest

from fraud_buster.automation import packet, hypotheses
from fraud_buster.contracts.errors import IntegrityFailure
from tests.unit.automation.test_packet import case, paired, context, source, SUBJECT


def run(ctx):
    proof = packet.build(case(), ctx)
    result = hypotheses.evaluate(proof)
    assert result == hypotheses.evaluate(proof)
    ids = {row["id"] for row in proof["facts"]}
    for item in result["checks"]:
        assert item["evidence_refs"] and ids.issuperset(item["evidence_refs"])
        assert item["required"] and item["reason"]
    assert result['metrics']['target_pct'] == 80
    return result


def select(result, kind, code="97530", month=None):
    return next(r for r in result['checks'] if r['kind'] == kind and r['code'] == code
                and (not month or r['month'] == month))


def test_conversion_evidence_is_not_a_service_volume_resolution():
    result = run(paired())
    change = select(result, 'conversion', month='2022-12')
    assert change['status'] == 'supported' and change['question'] == 'identifiers'
    assert change['calculation']['restored_ids'] == 569
    assert select(result, 'duplicates')['status'] == 'missing_evidence'
    assert select(result, 'staffing')['status'] == 'missing_evidence'
    assert result['metrics']['skipped'] and result['metrics']['executed']


def test_replacement_and_repeat_are_only_candidates_within_the_final_code():
    result = run(paired('discrepancy'))
    assert select(result, 'substitution', '97110')['status'] == 'supported'
    assert select(result, 'duplicates', '97110')['status'] == 'supported'
    assert select(result, 'duplicates')['status'] == 'contradicted'
    assert select(result, 'payer_rules')['payer'] == 'Payer 1'
    assert select(result, 'splits')['status'] == 'contradicted'
    assert select(result, 'expansion')['status'] == 'contradicted'


def test_growth_capacity_and_conflicting_evidence_with_missing_prerequisites():
    sources = dict(
        enrollment=source(dict(members=330, baseline_members=30, baseline_caseload=9, caseload=6)),
        organization=source(dict(expansion_documented=True)),
        capacity=source(dict(staff_hours=9, scheduled_hours=10, required_hours=8,
                             service_days=11, documented_days=10, authorized_units=3,
                             billed_units=7, modifiers_valid=False)))
    rows = []
    from fraud_buster.detection.growth import month_index, month_name
    for i in range(9):
        month = month_name(month_index('2022-06')+i)
        rows.append(dict(npi='another', month=month, code='97530', count=5 if i<6 else 50))
        rows.append(dict(npi=SUBJECT['npi'], month=month, code='97530',
                         count=5, units=1 if i<6 else 100))
    result = run(context() | dict(sources=sources, observations=rows))
    for kind in ('staffing', 'schedule', 'expansion', 'enrollment', 'units', 'peer_trend'):
        assert select(result, kind)['status'] == 'supported'
    for kind in ('caseload', 'service_dates', 'modifiers', 'authorization'):
        assert select(result, kind)['status'] == 'contradicted'
    assert select(result, 'enrollment')['contrary_refs']
    sources['capacity'] = source(dict(staff_hours=1))
    result = run(context() | dict(sources=sources))
    assert select(result, 'staffing')['status'] == 'missing_evidence'
    assert select(result, 'units')['status'] == 'missing_evidence'


def test_incomplete_rule_coverage_and_unaligned_handoffs_cannot_clear_a_lead():
    ctx = paired('discrepancy')
    ctx['paired_records'][0].payload['paired_review']['policies'][1]['complete'] = False
    result = run(ctx)
    assert select(result, 'payer_rules', '97110')['status'] == 'inconclusive'
    assert select(result, 'duplicates', '97110')['status'] == 'missing_evidence'
    ctx = paired()
    ctx['paired_records'][0].payload['paired_review']['handoffs'][0]['stages']['conversion'] = None
    assert select(run(ctx), 'conversion', month='2022-12')['status'] == 'inconclusive'


def test_tamper_guard_and_reasoned_analyst_annotation_preserves_machine_result():
    proof = packet.build(case(), context())
    first = hypotheses.evaluate(proof)
    item = first['checks'][0]
    note = dict(check_id=item['id'], reason='Recheck payer coverage', actor='reviewer')
    result = hypotheses.evaluate(proof, overrides=[note])
    assert result['metrics']['overrides'] == 1 and result['overrides'] == [note]
    assert first['checks'] == result['checks']
    with pytest.raises(ValueError):
        hypotheses.evaluate(proof, overrides=[note | dict(reason=' ')])
    with pytest.raises(IntegrityFailure):
        hypotheses.evaluate(proof | dict(case_id='other'))


def test_later_payment_edition_cannot_replace_the_pinned_analysis():
    proof = packet.build(case(), paired('discrepancy'))
    refs = next(item['dependencies'] for item in proof['facts'] if item['kind'] == 'paired')
    payments = dict(evidence_refs=refs, groups=[dict(id='g', code='97530', reason='possible_repeat')])
    assert select(hypotheses.evaluate(proof, payments=payments), 'payment_trace')['status'] == 'inconclusive'
    with pytest.raises(IntegrityFailure):
        hypotheses.evaluate(proof, payments=payments | dict(evidence_refs=['old']))


def test_verified_supplements_are_subject_and_window_bound(monkeypatch):
    from fraud_buster.automation import inputs
    from fraud_buster.deep_dive.source import SCOPE
    scope = dict(npi=SUBJECT['npi'], program='Medicaid', provider_role='billing', service='97530',
                 observation_start='2022-06-01', observation_end='2023-02-28')
    supplement = dict(supplement_id='f'*64, media_type='application/json', required_scopes=[SCOPE],
                      known_at='2025-01-01', retrieved_at='2025-01-01',
                      applicability_scope=scope, conflicts=[])
    monkeypatch.setattr(inputs, 'supplement_bytes', lambda _: b'{"contract":"aggregate.v1","capacity":{"staff_hours":4}}')
    record = case() | dict(supplements=[supplement])
    assert inputs.with_supplements(record, context())['sources']['capacity']['data']['staff_hours'] == 4
    for changes in (dict(conflicts=['in dispute']), dict(known_at='2030-01-01'),
                    dict(applicability_scope=scope | dict(npi='invalid'))):
        assert not inputs.with_supplements(record | dict(supplements=[supplement | changes]), context())['sources']
    monkeypatch.setattr(inputs, 'supplement_bytes', lambda _: b'invalid')
    assert not inputs.with_supplements(record, context())['sources']


def test_restricted_receipts_resolve_the_current_authorized_edition(monkeypatch):
    from fraud_buster.automation import inputs
    from fraud_buster.contracts.errors import Forbidden
    ctx = paired()
    ref = ctx['paired_records'][0]
    key = ref.edition().evidence_id
    request = dict(question_id='volume', conflict=False, history=[
        ref.edition().model_dump() | dict(evidence_id=key)])
    response = dict(restricted=False, source=dict(classification='synthetic'),
                    evidence=dict(requests=[request]))
    monkeypatch.setattr(inputs, 'operate', lambda *a: response)
    monkeypatch.setattr(inputs.registry, 'approved', lambda *a: {key:ref})
    args = (None, case(), ctx['actor'], {})
    assert inputs.receipts(*args)['paired_records'] == [ref]
    request['conflict'] = True
    assert not inputs.receipts(*args)['paired_records']
    request['conflict'] = False
    monkeypatch.setattr(inputs.registry, 'approved', lambda *a: {})
    with pytest.raises(Forbidden):
        inputs.receipts(*args)
    response['restricted'] = True
    with pytest.raises(Forbidden):
        inputs.receipts(*args)
