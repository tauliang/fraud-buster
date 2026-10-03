"""R002 reconciles dated references; it does not estimate improper payments."""
from typing import Literal
from pydantic import Field, model_validator
from fiscal_sentry.references.adapters import Strict
from fiscal_sentry.references.temporal import validate_match
from fiscal_sentry.quality.contracts import Hash
from fiscal_sentry.detection.contracts import Commit
from fiscal_sentry.contracts.identity import canonical_id

Category = Literal['conflicting_status','contemporaneous_action','boundary_ambiguity']


class R002Config(Strict):
    implementation_commit: Commit
    reference_policy_hash: Hash | None = None
    categories: list[Category] = Field(min_length=1)
    selection_reviewer: str | None = None
    selection_evidence: str | None = None

    @model_validator(mode='after')
    def reviewed_selection(self):
        if len(set(self.categories)) != len(self.categories):
            raise ValueError('Categories must be distinct')
        if bool(self.selection_reviewer) != bool(self.selection_evidence):
            raise ValueError('Reviewer and selection evidence must be supplied together')
        for value in (self.selection_reviewer,self.selection_evidence):
            if value is not None and (not value.strip() or value != value.strip()):
                raise ValueError('Review identifiers must be nonblank and exact')
        return self


def evaluate_status(match:dict[str,object],rule:dict[str,object])->dict[str,object]:
    from fiscal_sentry.detection.registry import validate_rule
    value=validate_match(match);record=validate_rule(rule)
    if record['rule_id']!='R002':raise ValueError('R002 requires its own resolved rule')
    config=R002Config.model_validate(record['config'])
    blocked=(value['capability']['status']!='available' or not config.selection_reviewer
             or config.reference_policy_hash!=value['policy_hash'])
    unavailable=value['temporal_status'] in {'unusable_identity','insufficient_history','no_public_match'}
    categories=[category for category in config.categories if category in value['categories']]
    candidate=None
    if not blocked and not unavailable and categories:
        payload={'rule_id':'R002','rule_hash':record['rule_hash'],'config_hash':record['config_hash'],
                 'match_id':value['match_id'],'subject':value['subject'],'scope':value['scope'],
                 'month':value['month'],'categories':categories,'reference_scopes':value['reference_scopes'],
                 'matching_locators':value['matching_locators'],'exhibits':value['exhibits'],
                 'limitations':value['limitations'],'label':'Dated reference reconciliation context'}
        candidate=payload|{'signal_id':canonical_id('status_signal',payload)}
    outcome='blocked' if blocked else 'not_evaluable' if unavailable else 'completed_with_signals' if candidate else 'completed_without_signals'
    return {'contract_version':1,'rule_id':'R002','rule_hash':record['rule_hash'],'config_hash':record['config_hash'],
            'match_id':value['match_id'],'outcome':outcome,'candidate':candidate,
            'counts':None if blocked or unavailable else {'evaluated_units':1,'candidate_units':int(candidate is not None)},
            'temporal_status':value['temporal_status'],'program_scope_status':value['program_scope_status'],
            'history_completeness':value['history_completeness'],'knowledge_status':value['knowledge_status'],
            'reasons':['reviewed_mapping_or_category_selection_unavailable'] if blocked else [value['temporal_status']] if unavailable else [],
            'limitations':value['limitations']}
