"""Identity-set stability and hub-removal sensitivity, never fraud inference."""
from collections import Counter
import networkx as nx


def jaccard(a,b):
    a=set(a);b=set(b)
    return len(a&b)/len(a|b) if a|b else 0.0


def partition(graph,seed=77,resolution=1.0):
    if not graph.number_of_edges():return [{n} for n in sorted(graph.nodes)]
    return sorted(nx.community.louvain_communities(graph,weight='weight',seed=seed,resolution=resolution),key=lambda x:sorted(x))


def _index_partition(groups):
    return {member: (index, len(group)) for index, group in enumerate(groups) for member in group}


def _best_overlap(members, index):
    intersections = Counter(index[member] for member in members if member in index)
    return max((n / (len(members) + size - n) for (_, size), n in intersections.items()), default=0.0)


def _sensitivities(graph, members, variants, history):
    members = set(members)
    stability = min(_best_overlap(members, index) for index in variants)
    previous=[]
    for index in history:
        overlap = _best_overlap(members, index)
        if overlap<.6:break
        previous.append(overlap)
    sub=graph.subgraph(members).copy()
    hub=max(sorted(sub),key=lambda n:sub.degree(n)) if sub else None
    if hub is not None:sub.remove_node(hub)
    return dict(parameter_stability=stability,persistent_months=1+len(previous),previous_jaccard=previous,
                stable=stability>=.6 and len(previous)==2,removed_hub=hub,
                hub_removed_largest_component=max((len(c) for c in nx.connected_components(sub)),default=0),
                interpretation='sensitivity_not_fraud_or_innocence')


def sensitivity_results(graph, groups, history):
    if not groups:
        return []
    variants = [_index_partition(partition(graph, seed, resolution))
                for seed in (77, 78, 79) for resolution in (.5, 1., 2.)]
    previous = [_index_partition(groups) for groups in reversed(history[-2:])]
    return [_sensitivities(graph, members, variants, previous) for members in groups]


def sensitivities(graph, members, history):
    return sensitivity_results(graph, [members], history)[0]
