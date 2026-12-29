"""Independent simulations only. These small ledgers do not represent HHS patients."""

from fraud_buster.deep_dive.payments import MONTHS


def event(sequence, kind, cents=0, units=0, decided_on='2023-03-01'):
    return dict(event_id=f'evt-{sequence}', previous=f'evt-{sequence-1}' if sequence > 1 else None,
                sequence=sequence, kind=kind, amount_cents=cents, covered_units=units,
                decided_on=decided_on)


def line(number, month='2022-12', patient=1, units=4):
    return dict(
        line_id=f'ln_{number:012x}', program='program-A', payer='payer-A',
        biller_key='synthetic-biller', patient_key=f'protected-patient-{patient}',
        clinician_key=f'protected-clinician-{patient}', servicing_role='rendering',
        claim_key=f'protected-claim-{number}', line_key='line-1', encounter_key=None,
        cross_payer_match=None, code='97530', service_date=f'{month}-{patient:02}',
        release='included', units=units, modifiers=['GP'],
        events=[event(1, 'submitted'), event(2, 'paid', units * 2000, units)],
    )


def claims(scenario='exception'):
    assert scenario in ('exception', 'split', 'expansion', 'unexplained')
    result = dict(
        contract_version=1, source_record='claims', source_version='v1',
        biller_key='synthetic-biller', as_of='2025-12-31', currency='USD',
        coverage=[dict(program='program-A', payer='payer-A', month=m, complete=True,
                       policy_version='schedule-v1') for m in MONTHS],
        published={}, lines=[],
    )
    for index, month in enumerate(MONTHS):
        surge = index >= 6
        count = 2 if not surge else {'exception': 5, 'split': 8, 'expansion': 4, 'unexplained': 4}[scenario]
        result['published'][month] = count
        for position in range(1, count + 1):
            # The first five opaque aliases are the December clinical examples.
            number = position if index == 6 else 100 * (index + 1) + position
            split = surge and scenario == 'split'
            patient = (position - 1) // 4 + 1 if split else position
            duplicate = index == 6 and scenario == 'exception' and position == 2
            row = line(number, month, 1 if duplicate else patient, 1 if split else 4)
            if split:
                row['claim_key'] = f'bundle-{month}-{patient}'
                row['line_key'] = f'unit-{position}'
                row['encounter_key'] = f'encounter-{month}-{patient}'
            if index == 6 and scenario == 'exception' and position == 1:
                row['events'] = [event(1, 'submitted'), event(2, 'paid', 10000, 4),
                                 event(3, 'reversed', 10000), event(4, 'replaced', 8000, 4)]
            result['lines'].append(row)
    return result
