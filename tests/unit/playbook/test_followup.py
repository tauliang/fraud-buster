from datetime import UTC, datetime, timedelta

import pytest

from fraud_buster.contracts.errors import IdempotencyConflict
from fraud_buster.playbook.followup import Finding, checkpoint, reconcile


START = datetime(2023, 1, 1, tzinfo=UTC)
QUESTIONS = {'units': 'Did reporting units change?', 'mix': 'Did the service mix change?'}


def finding(day, **changes):
    return Finding.model_validate(
        dict(
            classification='investigator',
            authority='payer',
            finding_id='A:21',
            source_record='ledger:11',
            version='R1',
            case_id='00000000-0000-4000-8000-000000000001',
            round_id='00000000-0000-4000-8000-000000000002',
            question_id='units',
            effective_start='2021-01-01',
            effective_end='2021-01-31',
            available_at=(START + timedelta(days=day)).isoformat(),
            outcome='explained',
            scope=dict(dataset='payer', cohort='private', program='Medicaid', provider_role='billing'),
        )
        | changes
    )


def event(day, **changes):
    return dict(finding=finding(day, **changes), received_at=START + timedelta(days=day), actor='r3')


def test_exact_boundaries_and_corrections_do_not_rewrite_earlier_decisions():
    original = event(90)
    first = checkpoint(QUESTIONS, [original], START, START + timedelta(days=180), 90)
    assert first['counts']['explained'] == 1 and first['counts']['pending'] == 1
    assert first['denominator'] == 2 and first['status'] == 'due'
    assert first['items'][0]['outcome'] == 'explained'
    correction = event(91, version='R2', supersedes='R1', outcome='data_defect')
    another = event(
        180,
        question_id='mix',
        authority='independent_audit',
        finding_id='B:12',
        source_record='audit:8',
        outcome='independently_supported',
    )
    events = [original, correction, another]
    assert first == checkpoint(QUESTIONS, events, START, START + timedelta(days=180), 90)
    second = checkpoint(QUESTIONS, events, START, START + timedelta(days=180), 180)
    assert second['status'] == 'completed'
    assert second['counts'] == dict(
        pending=0, unresolved=0, explained=0, data_defect=1, independently_supported=1
    )
    assert second['items'][0]['sources'][0]['version'] == 'R2'
    assert second['items'][0]['sources'][0]['supersedes'] == 'R1'


def test_late_ingestion_and_no_data_are_visible():
    later = event(20)
    later['received_at'] = START + timedelta(days=90, microseconds=1)
    for days, status in [(50, 'pending'), (90, 'due'), (100, 'due')]:
        view = checkpoint(QUESTIONS, [later], START, START + timedelta(days=days), 90)
        assert view['status'] == status and view['counts']['pending'] == 2
        assert view['missing_evidence'] == 2
        assert view['items'][0]['sources'] == []
    view = checkpoint(QUESTIONS, [later], START, later['received_at'], 180)
    assert view['missing_evidence'] == 1 and view['counts']['explained'] == 1
    assert view['items'][0]['sources'][0]['actor'] == 'r3'


def test_conflicts_retransmissions_and_correction_chain():
    original = event(30)
    duplicate = event(30, source_record='different:publication')
    assert not reconcile([original], duplicate['finding'])
    for edit in [
        dict(outcome='data_defect'),
        dict(version='R2'),
        dict(version='R2', supersedes='R0'),
        dict(version='R2', supersedes='R1', authority='independent_audit'),
        dict(finding_id='B'),
        dict(finding_id='B', source_record='other', version='R2', supersedes='R1'),
        dict(classification='synthetic'),
    ]:
        with pytest.raises(IdempotencyConflict):
            reconcile([original], finding(30, **edit))
    corrected = event(31, version='R2', supersedes='R1', outcome='independently_supported')
    assert reconcile([original], corrected['finding'])
    assert not reconcile([original, corrected], duplicate['finding'])
    contradictory = event(31, finding_id='other', source_record='B', authority='independent_audit')
    result = checkpoint(
        QUESTIONS, [original, corrected, contradictory], START, START + timedelta(days=91), 90
    )
    assert result['items'][0]['conflict'] and result['counts']['unresolved'] == 1
    assert len(result['items'][0]['sources']) == 2
    assert result['counts']['independently_supported'] == 0


@pytest.mark.parametrize(
    'values',
    [
        {'authority': 'AI'},
        {'authority': 'reviewer'},
        {'available_at': '2023-01-01'},
        {'effective_end': '2020-01-01'},
        {'effective_start': 'not a date'},
        {'supersedes': 'R1'},
        {'actor': 'spoofed'},
        {'question_id': ''},
    ],
)
def test_reject_untrusted_or_ambiguous_metadata(values):
    with pytest.raises(ValueError):
        finding(21, **values)
