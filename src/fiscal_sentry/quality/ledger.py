"""Conserved original-row populations, never silent source deduplication."""
from collections import Counter, defaultdict
from datetime import date, datetime
import re

from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.curation.common import npi
from fiscal_sentry.quality.contracts import QualityPolicy

CAPABILITIES = {'count_history','monetary_comparison','product_analysis','reference_context'}
PRECEDENCE = ('structural_failure','invalid_period','invalid_count','unusable_identity',
              'unresolved_duplicate_grain','unsupported_code','missing_reference_context','unresolved_amount_semantics')


def _locator(row, policy):
    if not isinstance(row, dict):
        raise ValueError('Typed source row must be an object')
    coordinates = ('row_group','row_in_group','physical_ordinal')
    if any(type(row.get(key)) is not int or row[key]<0 for key in coordinates):
        raise ValueError('Physical coordinates are missing or invalid')
    revision = row.get('source_revision_id')
    if revision not in policy.scope.revision_ids or row.get('dataset') != policy.scope.dataset or row.get('program') != policy.scope.program:
        raise ValueError('Row does not belong to the pinned scope')
    expected = canonical_id('source_row', {'revision_id':revision, 'row_group':row['row_group'], 'row_in_group':row['row_in_group']})
    if row.get('source_row_id') != expected:
        raise ValueError('Source row identity does not match physical coordinates')
    return {key:row[key] for key in ('source_revision_id',*coordinates,'source_row_id')}


def _rowset(locators, category, scope_hash, version):
    ordered = sorted(locators, key=lambda r:(r['source_revision_id'],r['row_group'],r['row_in_group']))
    payload = {'contract_version':1,'category':category,'scope_hash':scope_hash,
               'extraction_policy_version':version,'rows':len(ordered),'locators':ordered}
    return payload | {'sha256':canonical_id('source_row_set',payload)}


def build_ledger(rows, capability: str, policy: dict[str, object]) -> dict[str, object]:
    """Consume a complete declared cohort of typed rows, within its explicit cap.

    Iterator/I/O failures propagate without returning a partial assessment.
    Exceeding max_rows also fails visibly; full-source execution must choose a
    measured population bound or a later out-of-core ledger implementation.
    """
    model = QualityPolicy.model_validate(policy)
    if capability not in CAPABILITIES:
        raise ValueError('Unknown quality capability')
    scope = model.scope.model_dump()
    root_scope_hash = canonical_id('quality_scope',scope)
    scope_hash = canonical_id('quality_assessment_scope',{'scope':scope,'capability':capability})
    profiles, cache = {}, {}
    records, grains, seen, normalization = [], defaultdict(list), set(), set()
    spending = scope['dataset'] in ('hcpcs','ndc')
    roles = ('billing_npi', ('servicing_npi' if scope['dataset']=='hcpcs' else 'prescribing_npi')) if spending else ('npi',)
    for row in rows:
        if len(records) >= model.max_rows:
            raise ValueError('Quality population exceeds its declared row budget')
        locator = _locator(row,model)
        if locator['source_row_id'] in seen:
            raise ValueError('Repeated physical locator is not a distinct source observation')
        seen.add(locator['source_row_id'])
        flags = row.get('flags')
        if not isinstance(flags,list) or any(not isinstance(flag,str) for flag in flags):
            raise ValueError('Typed flags must be a list of strings')
        flags = set(flags)
        normalization_hash = row.get('policy_hash')
        if not isinstance(normalization_hash,str) or not re.fullmatch(r'[0-9a-f]{64}',normalization_hash):
            flags.add('structural_failure')
        else:
            normalization.add(normalization_hash)
        identities = {}
        for role in roles:
            raw = row.get(role+'_raw',row.get(role))
            key = (type(raw).__name__, raw.strip() if isinstance(raw,str) else repr(raw))
            if key not in cache:
                cache[key] = npi(raw)
            identities[role], category = cache[key]
            profile = profiles.setdefault(role,{'rows':Counter(),'distinct_keys':defaultdict(set)})
            profile['rows'][category] += 1
            profile['distinct_keys'][category].add(key)
            if category != 'structurally_valid':
                flags.add(role+':'+category)
                if role == roles[0]:
                    flags.add('unusable_identity')
        if spending:
            period = row.get('service_month')
            if not isinstance(period,date) or isinstance(period,datetime) or period.day!=1:
                flags.add('invalid_period')
            lines, beneficiaries = row.get('released_lines'),row.get('beneficiaries')
            if (type(lines) is int and model.minimum_lines is not None and lines<model.minimum_lines
                    or type(beneficiaries) is int and model.minimum_beneficiaries is not None and beneficiaries<model.minimum_beneficiaries):
                flags.add('suppression_violation')
            if (type(lines) is not int or type(beneficiaries) is not int or not 0<=lines<2**63 or not 0<=beneficiaries<2**63
                    or beneficiaries>lines or model.minimum_lines is not None and lines<model.minimum_lines
                    or model.minimum_beneficiaries is not None and beneficiaries<model.minimum_beneficiaries):
                flags.add('invalid_count')
            code_field = 'hcpcs' if scope['dataset']=='hcpcs' else 'ndc'
            code = row.get(code_field)
            if scope['dataset']=='hcpcs':
                if not isinstance(code,str) or not re.fullmatch(r'[A-Z0-9]{5}',code):
                    flags.add('unsupported_code')
            elif capability in ('product_analysis','monetary_comparison') and row.get('product_status')!='validated':
                flags.add('unsupported_code')
            grain = canonical_id('public_spending_grain', {'dataset':scope['dataset'],
                'revision_id':row['source_revision_id'],'identities':identities,'code':code,'month':period})
            grains[grain].append(len(records))
        if model.require_reference and row.get('reference_status') != 'known_overlap':
            flags.add('missing_reference_context')
        if capability=='monetary_comparison' and (row.get('amount_status')!='valid' or row.get('amount_semantics_status')!='qualified'):
            flags.add('unresolved_amount_semantics')
        records.append((locator,flags))
    duplicate_groups = []
    for grain, indexes in sorted(grains.items()):
        if len(indexes)>1:
            duplicate_groups.append({'grain_hash':grain,'rows':len(indexes),
                'row_set':_rowset([records[i][0] for i in indexes],'duplicate_grain',scope_hash,model.version)})
            for index in indexes:
                records[index][1].add('unresolved_duplicate_grain')
    populations, flag_populations, overlap = defaultdict(list),defaultdict(list),Counter()
    for locator, flags in records:
        reason = next((reason for reason in PRECEDENCE if reason in flags),'selected')
        populations[reason].append(locator)
        for flag in flags:
            flag_populations[flag].append(locator)
        overlap.update(flags)
    selected = len(populations['selected'])
    exclusions = {reason:len(populations[reason]) for reason in PRECEDENCE if populations[reason]}
    checks = {'conservation':'passed','locators':'passed','scope':'passed',
        'structural':'failed' if exclusions.get('structural_failure') else 'passed',
        'counts':('failed' if overlap['invalid_count'] else 'passed') if spending else 'not_evaluated',
        'suppression':('failed' if overlap['suppression_violation'] else 'passed') if spending and model.minimum_lines is not None and model.minimum_beneficiaries is not None and model.suppression_basis else 'not_evaluated',
        'duplicate_grain':'failed' if duplicate_groups else 'passed',
        'amount_semantics':'not_evaluated' if overlap['unresolved_amount_semantics'] else ('passed' if capability=='monetary_comparison' else 'not_evaluated')}
    checks.update({'upstream:'+key:value for key,value in model.upstream_checks.items()})
    result = {'contract_version':1,'kind':'source_quality','capability':capability,'scope':scope,
        'scope_hash':scope_hash,'root_scope_hash':root_scope_hash,'policy_hash':canonical_id('quality_policy',model.model_dump()),
        'policy_version':model.version,'input_rows':len(records),'retained_rows':len(records)-exclusions.get('structural_failure',0),
        'structurally_rejected_rows':exclusions.get('structural_failure',0),'selected_rows':selected,
        'primary_exclusions':exclusions,'overlapping_flags':dict(sorted(overlap.items())),
        'duplicate_grain_resolved':not duplicate_groups,'duplicate_groups':duplicate_groups,
        'row_sets':{reason:_rowset(values,reason,scope_hash,model.version) for reason,values in populations.items() if values or reason=='selected'},
        'flag_row_sets':{flag:_rowset(values,flag,scope_hash,model.version) for flag,values in sorted(flag_populations.items())},
        'normalization_policy_hashes':sorted(normalization),'checks':checks,
        'result':'failed' if 'failed' in checks.values() else 'passed',
        'identifier_profiles':{role:{'rows':dict(profile['rows']), 'distinct':{key:len(values) for key,values in profile['distinct_keys'].items()}}
                               for role,profile in profiles.items()}}
    result['ledger_id'] = canonical_id('quality_ledger',result)
    return result
