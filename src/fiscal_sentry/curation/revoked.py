"""Program action observations do not imply complete historical status."""
from fiscal_sentry.curation.common import calendar_date, identifier, normalize_npi

REQUIRED = {'npi', 'enrollment_id', 'raw_effective_date', 'raw_bar_expiration'}


def normalize(row, policy):
    result = {'program': 'Medicare', 'flags': [], 'history_completeness': 'unknown'}
    normalize_npi(result, row, 'npi')
    result['enrollment_id'], result['enrollment_id_status'] = identifier(row['enrollment_id'])
    for raw, field in (('raw_effective_date', 'effective_date'), ('raw_bar_expiration', 'bar_expiration')):
        value, status = calendar_date(row[raw], policy)
        result.update({raw: row[raw], field: value, field+'_status': status})
        if status != 'valid':
            result['flags'].append(field+':'+status)
    return result
