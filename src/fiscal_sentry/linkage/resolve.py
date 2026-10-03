"""Exact usable NPI groups and explicit blocked uncertain-link populations."""
from collections import defaultdict
from itertools import combinations
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.curation.common import npi
from fiscal_sentry.linkage.contracts import ResolveConfig, day, verified_observation


def resolve_entities(records: list[dict[str,object]],config: dict[str,object])->dict[str,object]:
    cfg=ResolveConfig.model_validate(config)
    if not isinstance(records,list) or not records or len(records)>cfg.max_records:
        raise ValueError('Nonempty bounded observation population required')
    if len(records)*(len(records)-1)//2>cfg.max_pairs:
        raise ValueError('Pair comparison budget exceeded')
    rows=[verified_observation(r) for r in records]
    if len({r.record_id for r in rows})!=len(rows): raise ValueError('Duplicate observation identity')
    for row in rows:
        if row.scope!=cfg.scope or row.activation!=cfg.activation or day(row.observed_at)>day(cfg.as_of):
            raise ValueError('Scope, activation or as-of observation mismatch')
    rows.sort(key=lambda r:r.record_id)
    normalized=[];groups=defaultdict(list)
    for row in rows:
        value,status=npi(row.npi_raw)
        normalized.append(row.model_dump()|{'npi':value,'npi_status':status,'registry_status':'unresolved'})
        if status=='structurally_valid': groups[value].append(row)
    exact=[]
    for value,members in sorted(groups.items()):
        if len(members)<2:continue
        observations=[{'record_id':r.record_id,'observed_at':r.observed_at,'evidence':r.evidence.model_dump()} for r in members]
        payload={'scope':cfg.scope.model_dump(),'npi':value,'observations':observations}
        exact.append(payload|{'link_id':canonical_id('exact_npi_observation_link',payload),
                              'interpretation':'same_usable_identifier_not_registry_confirmation'})
    uncertainty=[]
    for left,right in combinations(rows,2):
        ln,ls=npi(left.npi_raw);rn,rs=npi(right.npi_raw)
        reasons=[]
        if left.address and left.address==right.address:reasons.append('shared_address_not_identity')
        if ls==rs=='structurally_valid' and ln==rn and left.name and right.name and left.name!=right.name:
            reasons.append('changed_names')
        if ls==rs=='structurally_valid' and ln!=rn and (
                (left.address and left.address==right.address) or (left.name and left.name==right.name)):
            reasons.append('contradictory_exact_identifiers')
        for reason in reasons:
            uncertainty.append({'record_ids':[left.record_id,right.record_id],'reason':reason,
                                'observed_at':[left.observed_at,right.observed_at]})
    semantic={'config':cfg.model_dump(),'observations':[r.model_dump() for r in rows]}
    return {'contract_version':1,'resolution_id':canonical_id('identity_resolution',semantic),
            'scope':cfg.scope.model_dump(),'config_hash':canonical_id('linkage_config',cfg.model_dump()),
            'as_of':cfg.as_of,'records':normalized,'exact_links':exact,'uncertainty':uncertainty,
            'probabilistic_linkage_status':'blocked','candidate_links':None,'invented_npis':[],
            'blocked_populations':[{'record_ids':[r.record_id for r in rows],
                'reasons':['verified_dated_enrichment_and_reviewed_linkage_policy_unavailable']}],
            'source_identifiers_modified':False,'publication_allowed':False}
