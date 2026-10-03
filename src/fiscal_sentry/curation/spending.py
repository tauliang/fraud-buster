"""Shared spending diagnostics, kept at the released source grain."""
from decimal import Decimal
from fiscal_sentry.curation.common import amount, count, month, normalize_npi


def normalize_spending(row, policy, role):
    result = {'program': 'Medicaid', 'flags': []}
    for field in ('billing_npi', role+'_npi'):
        normalize_npi(result, row, field)
    for field, parser in (('service_month', month), ('released_lines', count), ('beneficiaries', count)):
        value, status = parser(row[field])
        result.update({field+'_raw': row[field], field: value, field+'_status': status})
        if status != 'valid':
            result['flags'].append(field+':'+status)
    value, status, difference = amount(row['source_amount'])
    result.update({'source_amount_raw': row['source_amount'], 'amount_decimal': value,
        'amount_status': status, 'amount_rounding_difference': difference,
        'metric_class': 'source_diagnostic', 'currency_assumption': policy.currency_assumption})
    if status != 'valid':
        result['flags'].append('source_amount:'+status)
    elif Decimal(str(row['source_amount'])) < 0:
        result['flags'].append('source_amount:negative_adjustment')
    return result
