"""Interpret calendar intervals only under explicit source policy."""
from datetime import timedelta
from fiscal_sentry.curation.common import calendar_date, identifier, normalize_npi

REQUIRED = {'npi', 'raw_start', 'raw_end'}


def normalize(row, policy):
    result = {'program': 'Medicaid', 'flags': [], 'raw_start': row['raw_start'], 'raw_end': row['raw_end'],
              'start': None, 'end_exclusive': None, 'interval_status': 'unsupported'}
    normalize_npi(result, row, 'npi')
    result['state'], result['state_status'] = identifier(row.get('state'))
    start, start_status = calendar_date(row['raw_start'], policy)
    end, end_status = calendar_date(row['raw_end'], policy)
    result.update({'start_status': start_status, 'end_status': end_status})
    if policy.end_mode == 'inclusive':
        if start_status != 'valid':
            result['interval_status'] = start_status
        elif end_status == 'missing' and policy.absent_end_open:
            result.update({'start': start, 'interval_status': 'open_ended'})
        elif end_status != 'valid':
            result['interval_status'] = end_status
        elif end < start:
            result['interval_status'] = 'reversed'
        else:
            try:
                result.update({'start': start, 'end_exclusive': end+timedelta(days=1), 'interval_status': 'interpreted'})
            except OverflowError:
                result['interval_status'] = 'overflow'
    if result['interval_status'] not in ('interpreted', 'open_ended'):
        result['flags'].append('interval:'+result['interval_status'])
    return result
