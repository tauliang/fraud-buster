"""Preserve NDC representation pending reviewed product interpretation."""
from fraud_buster.curation.common import identifier
from fraud_buster.curation.spending import normalize_spending

REQUIRED = {'billing_npi', 'prescribing_npi', 'ndc', 'service_month', 'source_amount', 'released_lines', 'beneficiaries'}


def normalize(row, policy):
    result = normalize_spending(row, policy, 'prescribing')
    value, status = identifier(row['ndc'])
    result.update({'ndc_raw': row['ndc'], 'ndc': value, 'ndc_status': status, 'product_status': 'unvalidated'})
    if status != 'present':
        result['flags'].append('ndc:'+status)
    return result
