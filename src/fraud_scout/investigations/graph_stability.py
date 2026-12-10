"""Identity-set stability and hub-removal sensitivity, never fraud inference."""
import networkx as nx


def jaccard(a,b):
    a=set(a);b=set(b)
    return len(a&b)/len(a|b) if a|b else 0.0


def partition(graph,seed=77,resolution=1.0):
    if not graph.number_of_edges():return [{n} for n in sorted(graph.nodes)]
    return sorted(nx.community.louvain_communities(graph,weight='weight',seed=seed,resolution=resolution),key=lambda x:sorted(x))


def sensitivities(graph,members,history):
    members=set(members);variants=[partition(graph,seed,resolution) for seed in (77,78,79) for resolution in (.5,1.,2.)]
    stability=min(max((jaccard(members,c) for c in groups),default=0.) for groups in variants)
    previous=[]
    for groups in reversed(history[-2:]):
        overlap=max((jaccard(members,g) for g in groups),default=0.)
        if overlap<.6:break
        previous.append(overlap)
    sub=graph.subgraph(members).copy()
    hub=max(sorted(sub),key=lambda n:sub.degree(n)) if sub else None
    if hub is not None:sub.remove_node(hub)
    return dict(parameter_stability=stability,persistent_months=1+len(previous),previous_jaccard=previous,
                stable=stability>=.6 and len(previous)==2,removed_hub=hub,
                hub_removed_largest_component=max((len(c) for c in nx.connected_components(sub)),default=0),
                interpretation='sensitivity_not_fraud_or_innocence')
