"""Evidence prerequisites remain explicit; correlated anomaly flags cannot corroborate."""
import os,calendar
from datetime import date
import jwt
import networkx as nx
from fraud_buster.investigations.io import config,require_inputs,load_json,store_json
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.references import interval_context


def authenticated_reviews(reviews,community_id,as_of,selection_hash=None):
    key=os.environ.get('FRAUD_BUSTER_REVIEW_PUBLIC_KEY')
    if not key or not reviews or set(reviews)!={'token'}:return []
    try:
        payload=jwt.decode(reviews['token'],key,algorithms=['EdDSA'],issuer='fraud-buster-review-events',audience='investigation-assessment',options={'require':['exp','iat','community_id','reviews']})
        if payload['community_id']!=community_id or selection_hash is not None and payload.get('selection_hash')!=selection_hash:return []
        return [r for r in payload['reviews'] if r.get('reviewer_id') and r.get('event_id') and r.get('case_id') and r.get('event_hash')
                and r.get('reviewed_at','9999')<=as_of and r.get('disposition') in ('supported_concern','unresolved','benign','data_defect')
                and r.get('mechanism') and r.get('benign_checks') and r.get('source_observation_ids')
                and (r['disposition']!='supported_concern' or r.get('fact_ids'))]
    except (jwt.PyJWTError,ValueError,TypeError,KeyError):return []


def assess_group(group,graph,stability,facts,reviews,as_of):
    members=sorted(set(group['members']));month=group['scope']['service_month'];reasons=[];affected={};qualified=[]
    edges=[e for e in graph['directed_edges'] if e['edge_type']=='observed_role_cooccurrence' and e['source_npi'] in members and e['target_npi'] in members and e['source_npi']!=e['target_npi']]
    network=nx.Graph();network.add_nodes_from(members);network.add_edges_from((e['source_npi'],e['target_npi']) for e in edges)
    if len(members)<3:reasons.append('fewer_than_three_distinct_npis')
    if not members or not nx.is_connected(network):reasons.append('relevant_observed_connectivity_missing')
    if not stability.get('stable') or stability.get('persistent_months',0)<3:reasons.append('three_month_stability_missing')
    latest={}
    for row in sorted(authenticated_reviews(reviews,group['community_id'],as_of),key=lambda r:(r.get('reviewed_at',''),r.get('sequence',0))):latest[(row['reviewer_id'],row['member_npi'])]=row
    records=[r for r in latest.values() if r['disposition']=='supported_concern']
    if len({r['reviewer_id'] for r in records})<2:reasons.append('authenticated_independent_review_missing')
    # The source selection records billing NPIs even when they have no incident edges.
    billing_seeds = set(graph.get('seeds', ()))
    for member in members:
        roles={role for e in graph['directed_edges'] for n,role in ((e['source_npi'],e.get('source_role','billing')),(e['target_npi'],e.get('target_role','servicing'))) if n==member}
        if member in billing_seeds:
            roles.add('billing')
        fact_ids=set();corroborating_ids=set()
        for role in roles:
            context=interval_context([f for f in facts if f.get('kind')=='exclusion' and f.get('authoritative') and f.get('match_basis')=='exact_npi'],member,role,month,as_of)
            if context['status']=='known_overlap':fact_ids.update(context['fact_ids'])
            historical=interval_context([f for f in facts if f.get('kind')=='exclusion' and f.get('authoritative') and f.get('match_basis')=='exact_npi' and f.get('history_coverage')=='qualified_historical_intervals'],member,role,month,as_of)
            if historical['status']=='known_overlap':corroborating_ids.update(historical['fact_ids'])
        first=date.fromisoformat(month+'-01');last=first.replace(day=calendar.monthrange(first.year,first.month)[1])
        conduct=[f for f in facts if f.get('npi')==member and f.get('eligible') and f.get('known_at','9999')<=as_of
                 and f.get('program')=='Medicaid' and set(f.get('roles',[]))&roles
                 and f.get('conduct_start','9999')<=first.isoformat() and f.get('conduct_end','0000')>=last.isoformat()
                 and (set(f.get('families',[]))&{group['scope']['family']} or set(f.get('hcpcs_codes',[]))&{e.get('hcpcs') for e in edges if member in (e['source_npi'],e['target_npi'])})]
        fact_ids.update(f['case_key'] for f in conduct);corroborating_ids.update(f['case_key'] for f in conduct)
        if fact_ids:affected[member]=sorted(fact_ids)
        applicable=[r for r in records if r.get('member_npi')==member and set(r['fact_ids'])<=corroborating_ids]
        if fact_ids and len({r['reviewer_id'] for r in applicable})>=2:qualified.append(member)
    if len(qualified)<2:reasons.append('independent_member_corroboration_missing')
    if stability.get('hub_removed_largest_component',0)<2:
        # A hub mechanism needs independently reviewed source/fact evidence for two affected members.
        central=[r for r in records if r.get('central_mechanism') and r.get('member_npi') in qualified]
        if len({r['member_npi'] for r in central})<2:reasons.append('hub_mechanism_not_independently_supported')
    return dict(community_id=group['community_id'],members=members,scope=group['scope'],status='credible_cluster' if not reasons else 'corroborated_concern' if qualified else 'provisional',
                reasons=reasons,affected_members=sorted(affected),contextual_members=sorted(set(members)-set(affected)),corroborated_members=qualified,
                member_fact_ids=affected,review_records=records,hypothesis='source_activity_with_applicable_independent_evidence',
                interpretation='potential_concern_not_confirmed_fraud')


def assess_clusters(communities,similarity,features,references,reviews,protocol,settings):
    cfg=config(protocol);require_inputs(protocol,communities,similarity,features,references)
    graphs={load_json(a)['graph_id']:load_json(a) for a in communities['payload']['graphs']}
    stability={r['community_id']:r for a in communities['payload']['stability'] for r in load_json(a)['communities']}
    # Known-case outcomes belong to retrospective evaluation, never novel discovery.
    facts=[r for a in references['payload']['interval_facts'] for r in load_json(a)]
    outputs=[];members=[]
    for artifact in communities['payload']['memberships']:
        item=load_json(artifact)
        for group in item['communities']:
            review=reviews.get(group['community_id']) if reviews else None
            assessment=assess_group(group,graphs[group['graph_id']],stability[group['community_id']],facts,review,cfg['as_of'])
            assessment.update(graph_id=group['graph_id'],stability=stability[group['community_id']])
            outputs.append(store_json(assessment,settings))
            members.append(store_json([dict(npi=n,community_id=group['community_id'],affected=n in assessment['affected_members'],corroborated=n in assessment['corroborated_members'],fact_ids=assessment['member_fact_ids'].get(n,[])) for n in assessment['members']],settings))
    review_artifacts=[store_json(reviews,settings)] if reviews else []
    return make_manifest('assessments',protocol,dict(clusters=outputs,member_assessments=members),inputs=[m['manifest_id'] for m in (communities,similarity,features,references)]+[a['sha256'] for a in review_artifacts],
                         artifacts=outputs+members+review_artifacts,reasons=['credibility_requires_authenticated_independent_review'] if not reviews else [])
