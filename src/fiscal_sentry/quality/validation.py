"""Verify producer identities and conserved populations at service boundaries."""
from copy import deepcopy
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.quality.contracts import Scope


def validate_ledger(value):
    if not isinstance(value,dict) or value.get('contract_version')!=1 or value.get('kind')!='source_quality':
        raise ValueError('A versioned source-quality ledger is required')
    detached=deepcopy(value)
    identity=detached.pop('ledger_id',None)
    if identity!=canonical_id('quality_ledger',detached):
        raise ValueError('Ledger identity does not match its population')
    scope=Scope.model_validate(value['scope']).model_dump()
    if value['scope_hash']!=canonical_id('quality_assessment_scope',{'scope':scope,'capability':value['capability']}) or value['root_scope_hash']!=canonical_id('quality_scope',scope):
        raise ValueError('Ledger scope does not match its pinned root population')
    counts=['input_rows','retained_rows','structurally_rejected_rows','selected_rows']
    if any(type(value.get(name)) is not int or value[name]<0 for name in counts):
        raise ValueError('Ledger row counts must be nonnegative integers')
    exclusions=value['primary_exclusions']
    if any(type(count) is not int or count<0 for count in exclusions.values()):
        raise ValueError('Exclusion counts are invalid')
    if value['input_rows']!=value['selected_rows']+sum(exclusions.values()) or value['retained_rows']+value['structurally_rejected_rows']!=value['input_rows']:
        raise ValueError('Quality populations do not conserve source rows')
    seen=set()
    for category,rowset in value['row_sets'].items():
        expected=value['selected_rows'] if category=='selected' else exclusions.get(category,0)
        payload={key:body for key,body in rowset.items() if key!='sha256'}
        if rowset['sha256']!=canonical_id('source_row_set',payload) or rowset['rows']!=len(rowset['locators']) or rowset['rows']!=expected:
            raise ValueError('Row-set manifest does not match its population')
        for locator in rowset['locators']:
            if locator['source_row_id'] in seen or locator['source_revision_id'] not in scope['revision_ids']:
                raise ValueError('Quality primary populations overlap or escape revision scope')
            seen.add(locator['source_row_id'])
    if len(seen)!=value['input_rows']:
        raise ValueError('Source row sets are incomplete')
    return deepcopy(value)
