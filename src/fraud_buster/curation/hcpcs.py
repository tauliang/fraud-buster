"""HCPCS source normalization without code-set qualification."""
from fraud_buster.curation.common import identifier
from fraud_buster.curation.spending import normalize_spending

REQUIRED = {'billing_npi', 'servicing_npi', 'hcpcs', 'service_month', 'source_amount', 'released_lines', 'beneficiaries'}


def normalize(row, policy):
    result = normalize_spending(row, policy, 'servicing')
    value, status = identifier(row['hcpcs'])
    result.update({'hcpcs_raw': row['hcpcs'], 'hcpcs': value, 'hcpcs_status': status})
    if status != 'present':
        result['flags'].append('hcpcs:'+status)
    return result
