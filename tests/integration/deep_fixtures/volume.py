"""Fictional growth and reporting records for the companion payment scenarios."""

from tests.integration.deep_fixtures.payments import claims


def observation(factor, status='supported', **changes):
    return dict(factor=factor, status=status, effective_start='2022-12-01',
                effective_end='2023-02-28', citation=None if status == 'unavailable' else f'ref-{factor}') | changes


def growth(scenario='exception'):
    observations = []
    if scenario == 'split':
        observations = [observation('software'), observation('bundling'), observation('staffing', 'unchanged')]
    elif scenario == 'expansion':
        new_lines = [l['line_id'] for l in claims(scenario)['lines'] if l['service_date'][-2:] in ('03', '04')]
        observations = [observation('staffing', line_ids=new_lines), observation('patients', line_ids=new_lines),
                        observation('clinics'), observation('enrollment'), observation('consolidation', 'unchanged')]
    else:
        observations = [observation('staffing', 'unavailable'), observation('policy', 'unchanged')]
    return dict(contract_version=1, source_record='growth', source_version='v1', claims_version='v1',
                linked_recipients=True, linked_clinicians=True, observations=observations)
