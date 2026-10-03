"""Resolve detached, sealed rule/config records; no mutable runtime defaults."""
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.detection.contracts import R001Config


def resolve_rule(rule_id: str,config: dict[str,object]) -> dict[str,object]:
    if rule_id=='R002':
        from fiscal_sentry.detection.status import R002Config
        params=R002Config.model_validate(config).model_dump()
        descriptor={'contract_version':1,'rule_id':'R002','rule_version':'1',
            'family':'dated_reference_reconciliation','implementation_commit':params['implementation_commit'],
            'subject_role':'billing','dataset':'hcpcs','evaluation_unit':'subject/month',
            'required_capabilities':['reviewed_reference_context'],
            'missingness_behavior':'absence_and_unknown_history_are_not_payment_findings',
            'evidence_calculation':'role_aware_half_open_interval_context',
            'priority_order':params['categories'],
            'benign_explanations':['Incomplete reference history','Different program or state scope','Later observation or action'],
            'additional_evidence_needed':['Source record review','Program and date qualification','Independent analyst review']}
        rule_hash=canonical_id('rule',descriptor)
        return descriptor|{'rule_hash':rule_hash,'config':params,
            'config_hash':canonical_id('rule_config',{'rule_hash':rule_hash,'config':params})}
    if rule_id!='R001':
        raise ValueError('Unknown rule identifier')
    params=R001Config.model_validate(config).model_dump()
    descriptor={'contract_version':1,'rule_id':'R001','rule_version':'1',
        'family':'persistent_released_line_growth','implementation_commit':params['implementation_commit'],
        'feature_contract':params['feature_contract'],'required_capabilities':params['required_capabilities'],
        'subject_role':params['subject_role'],'dataset':params['dataset'],'evaluation_unit':params['evaluation_unit'],
        'missingness_behavior':params['missingness_behavior'],'comparison_cohort':'same_subject_program_hcpcs',
        'minimum_history_months':9,'evidence_calculation':'exact_six_month_median_and_three_strict_comparisons',
        'priority_order':['persistence_desc','minimum_exact_ratio_desc','total_scoring_lines_desc','signal_id_asc'],
        'benign_explanations':['Seasonality or coding changes','Changes in provider operations','Preliminary public releases'],
        'additional_evidence_needed':['Source-cell verification','Provider and program context','Independent analyst review']}
    rule_hash=canonical_id('rule',descriptor)
    return descriptor | {'rule_hash':rule_hash,'config':params,
        'config_hash':canonical_id('rule_config',{'rule_hash':rule_hash,'config':params})}


def validate_rule(rule):
    if not isinstance(rule,dict) or rule.get('rule_id') not in {'R001','R002'} or not isinstance(rule.get('config'),dict):
        raise ValueError('A complete resolved rule record is required')
    resolved=resolve_rule(rule['rule_id'],rule['config'])
    if rule!=resolved:
        raise ValueError('Resolved rule identity or contract does not match configuration')
    return resolved
