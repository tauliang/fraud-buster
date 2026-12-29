"""Reporting-only known-conduct overlap; benchmark labels never rank discovery."""
import calendar
from datetime import date


def discovery_summary(clusters,graphs,cases,as_of):
    """Count source-corroborated new leads separately from established conduct.

    Assessment and package verification supply the evidence/review gates. This
    final comparison can only withhold a novelty claim; it cannot promote a lead.
    """
    overlaps=[];novel={};novel_clusters=0;credible=0
    for cluster in sorted(clusters,key=lambda c:c['community_id']):
        credible+=cluster['status']=='credible_cluster'
        if cluster['status'] not in ('credible_cluster','corroborated_concern'):
            continue
        scope=cluster['scope'];first=date.fromisoformat(scope['service_month']+'-01')
        last=first.replace(day=calendar.monthrange(first.year,first.month)[1])
        graph=graphs.get(cluster.get('graph_id'),{});new_members=[]
        for member in sorted(set(cluster.get('corroborated_members',[]))&set(cluster['members'])):
            roles=set();codes=set()
            for edge in graph.get('directed_edges',[]):
                if edge['source_npi']==member:roles.add(edge.get('source_role','billing'));codes.add(edge.get('hcpcs'))
                if edge['target_npi']==member:roles.add(edge.get('target_role','servicing'));codes.add(edge.get('hcpcs'))
            matches=sorted({c['case_key'] for c in cases if c.get('eligible') and c.get('npi')==member
                and c.get('program')=='Medicaid' and c.get('known_at','9999')<=as_of and set(c.get('roles',[]))&roles
                and c.get('conduct_start','9999')<=last.isoformat() and c.get('conduct_end','0000')>=first.isoformat()
                and (set(c.get('hcpcs_codes',[]))&codes or scope['family'] in c.get('families',[]))})
            item=dict(member_npi=member,community_id=cluster['community_id'],scope=scope)
            if matches:
                overlaps.append(item|dict(case_keys=matches,interpretation='known_conduct_scope_overlap_not_new_discovery'))
            else:
                # Missing observed role/service cannot establish a distinct new scope.
                if not roles or not codes:continue
                new_members.append(member);novel.setdefault((member,scope['family'],scope['service_month']),item)
        novel_clusters+=cluster['status']=='credible_cluster' and len(new_members)>=2
    return dict(identification_goal_achieved=bool(novel),credible_clusters=credible,
        novel_credible_clusters=novel_clusters,cluster_target_achieved=novel_clusters>0,
        novel_corroborated_leads=list(novel.values()),known_case_scope_overlaps=overlaps)
