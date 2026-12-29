"""Fictional policy thresholds for synthetic clinical testing only."""

from tests.integration.deep_fixtures.payments import claims


def plan():
    return dict(contract_version=1, sampled_on='2026-01-15', seed='demo-97530', per_month=2, high_units=4)


def rule(**overrides):
    return dict(program='program-A', payer='payer-A', code='97530', citation='ref-rule-a',
                version='exercise-rule-a', effective_start='2022-06-01', effective_end='2023-02-28',
                minimum_minutes=[10, 25, 40, 55], one_on_one_required=True, authorization_required=True,
                required_modifiers=['GP'], allowed_modifiers=['GP', '59']) | overrides


def record(line):
    key = line['line_id']
    suffix = key[-5:]
    stamp = dict(service_date=line['service_date'], recorded_on='2023-04-10',
                 clinician_key=line['clinician_key'])
    attended = stamp | dict(citation=f'attendance-{suffix}', status='attended')
    result = dict(
        contract_version=1, source_record='notes', source_version='v1', claims_version='v1',
        line_id=key, owner='clinical-team', next_action='independent_review',
        treatment=stamp | dict(citation=f'treatment-{suffix}', minutes=60, one_on_one=True),
        encounters=[attended], authorization=dict(citation=f'auth-{suffix}', approved=True,
            effective_start='2022-06-01', effective_end='2023-02-28'),
        checks=dict(citation=f'history-{suffix}', covering_clinician='excluded',
                    corrected_date='excluded', resubmission='excluded'),
        rules=[rule()], determination=None,
    )
    if key == 'ln_000000000001':
        result['treatment']['minutes'] = 45
        result['checks']['resubmission'] = 'verified'
        result['next_action'] = 'review_units'
        result['determination'] = dict(citation='ref-payer-01', decided_on='2025-10-20',
                                       rule_version='exercise-rule-a', allowable_cents=6000)
    elif key == 'ln_000000000002':
        result['encounters'].append(stamp | dict(status='overlap', citation='ref-conflict'))
        result['next_action'] = 'verify_encounter'
    elif key == 'ln_000000000003':
        result.update(treatment=None, next_action='obtain_note')
    elif key == 'ln_000000000004':
        result['encounters'].append(stamp | dict(status='canceled', citation='ref-original-date',
                                                   service_date='2022-12-02'))
        result['checks']['corrected_date'] = 'verified'
    elif key == 'ln_000000000005':
        result.update(encounters=[stamp | dict(status='no_service', citation='ref-no-visit')],
                      next_action='verify_encounter')
    return result


def notes():
    return dict(contract_version=1, source_record='notes', source_version='v1',
                records={row['line_id']: record(row) for row in claims()['lines']})
