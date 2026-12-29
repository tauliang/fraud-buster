"""Complete declared one-hop observed neighborhoods with bounded graph analysis."""
from importlib.metadata import version
from math import sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

import networkx as nx

from fraud_buster.contracts.identity import canonical_id
from fraud_buster.detection.growth import month_index
from fraud_buster.investigations.cohort_io import family_sources
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.graph_stability import partition, sensitivity_results
from fraud_buster.investigations.io import config, engine, literal, require_inputs, store_json
from fraud_buster.investigations.selections import selection_cohorts


_EMPTY_EDGES = """(SELECT NULL::VARCHAR AS source_npi, NULL::VARCHAR AS target_npi,
    NULL::VARCHAR AS source_role, NULL::VARCHAR AS target_role, NULL::VARCHAR AS hcpcs,
    NULL::VARCHAR AS family, NULL::VARCHAR AS service_month, NULL::BIGINT AS released_lines,
    NULL::BIGINT AS original_cells, NULL::VARCHAR AS edge_type, NULL::BIGINT AS source_global_degree,
    NULL::BIGINT AS target_global_degree, NULL::HUGEINT AS source_global_strength,
    NULL::HUGEINT AS target_global_strength WHERE FALSE)"""


# Policy 2 still bounds in-memory Louvain and serialized evidence. The lower
# protocol caps decide when to spill, rather than discarding observations.
SPILL_NODE_LIMIT = 25_000
SPILL_EDGE_LIMIT = 110_000


def observed_graph(db, edge_source, feature_id, selection, cfg, *, legacy=False,
                   scratch=None, disk_bytes=64 * 1024**2, metrics=None):
    """Project the frozen seed and edge inputs without materializing the full edge population."""
    scope = {key: selection[key] for key in ('family', 'service_month')}
    seeds = sorted({row['billing_npi'] for row in selection['seeds']})
    ids = ','.join(literal(npi) for npi in seeds)
    db.execute(f'''CREATE OR REPLACE TEMP VIEW scoped AS SELECT * FROM {edge_source}
        WHERE family={literal(scope['family'])} AND service_month={literal(scope['service_month'])}''')
    # Legacy snapshots used only incident nodes, including endpoints of self-loops.
    seed_nodes = '' if legacy else 'SELECT npi FROM seeds UNION '
    db.execute(f'''CREATE OR REPLACE TEMP TABLE nodes AS
        WITH seeds AS (SELECT unnest([{ids}]::VARCHAR[]) AS npi),
        incident AS (SELECT source_npi, target_npi FROM scoped
            WHERE source_npi IN (SELECT npi FROM seeds) OR target_npi IN (SELECT npi FROM seeds))
        {seed_nodes}SELECT source_npi AS npi FROM incident UNION SELECT target_npi FROM incident''')
    db.execute('''CREATE OR REPLACE TEMP VIEW induced AS SELECT * FROM scoped
        WHERE source_npi IN (SELECT npi FROM nodes) AND target_npi IN (SELECT npi FROM nodes)''')
    node_count, edge_count = db.execute('SELECT (SELECT count(*) FROM nodes), (SELECT count(*) FROM induced)').fetchone()
    oversized = node_count > cfg['max_graph_nodes'] or edge_count > cfg['max_graph_edges']
    if oversized and (legacy or cfg.get('version') != 2 or node_count > SPILL_NODE_LIMIT
                      or edge_count > SPILL_EDGE_LIMIT):
        return None, dict(requested_nodes=node_count, requested_edges=edge_count)

    ordered = 'SELECT * FROM induced ORDER BY source_npi,target_npi,hcpcs,service_month'
    if oversized:
        from fraud_buster.investigations.graph_progress import spill_edges
        rows, pair_totals = spill_edges(db, ordered, edge_count, scratch, disk_bytes, metrics)
    else:
        rows = db.execute(ordered).to_arrow_table().to_pylist()
        pair_totals = {}
        for row in rows:
            source, target = row['source_npi'], row['target_npi']
            if source == target:
                continue
            pair = tuple(sorted((source, target)))
            lines = row['released_lines']
            if legacy:
                lines /= sqrt(max(1, row['source_global_strength']) * max(1, row['target_global_strength']))
            pair_totals[pair] = pair_totals.get(pair, 0) + lines
    nodes = [npi for (npi,) in db.execute('SELECT npi FROM nodes ORDER BY npi').fetchall()]
    boundary = {npi: dict(external_neighbors=0, global_neighbors=0) for npi in nodes}
    strengths = dict.fromkeys(nodes, 0)
    boundary_rows = db.execute('''WITH incident AS (
            SELECT source_npi AS npi, target_npi AS other, released_lines FROM scoped
            WHERE source_npi IN (SELECT npi FROM nodes)
            UNION ALL
            SELECT target_npi, source_npi, released_lines FROM scoped
            WHERE target_npi IN (SELECT npi FROM nodes))
        SELECT npi, count(DISTINCT other), count(DISTINCT other) FILTER (WHERE other NOT IN (SELECT npi FROM nodes)),
            coalesce(sum(released_lines) FILTER (WHERE npi != other), 0)
        FROM incident GROUP BY npi''').fetchall()
    for npi, total, outside, strength in boundary_rows:
        boundary[npi] = dict(external_neighbors=outside, global_neighbors=total)
        strengths[npi] = strength
    external = db.execute('''SELECT count(*) FROM scoped
        WHERE (source_npi IN (SELECT npi FROM nodes)) != (target_npi IN (SELECT npi FROM nodes))''').fetchone()[0]

    analytical_edges = []
    for (source, target), total in sorted(pair_totals.items()):
        weight = total if legacy else total / sqrt(strengths[source] * strengths[target])
        analytical_edges.append(dict(source=source, target=target, weight=weight))

    descriptor = dict(scope=scope, seeds=seeds, nodes=nodes, directed_edges=rows, boundary=boundary,
                      external_edges=external, analytical_self_loops=0, analytical_edges=analytical_edges,
                      source_feature_manifest=feature_id, interpretation='observed_relationship_context_only',
                      complete_one_hop=True)
    if not legacy:
        descriptor.update(analytical_strengths=strengths,
                          analytical_weight_method='pair_lines / sqrt(full_incident_lines_u * full_incident_lines_v)')
    descriptor['graph_id'] = canonical_id('observed_graph', descriptor)
    return descriptor, None


def analyze_graph(descriptor, seed, config_hash, previous_groups):
    """Both execution policies use the same partition and sensitivity definitions."""
    graph_id, scope = descriptor['graph_id'], descriptor['scope']
    graph = nx.Graph()
    graph.add_nodes_from(descriptor['nodes'])
    graph.add_weighted_edges_from((edge['source'], edge['target'], edge['weight'])
                                  for edge in descriptor['analytical_edges'])
    groups = partition(graph, seed)
    stats = sensitivity_results(graph, groups, previous_groups)
    member_rows, stable_rows = [], []
    for group, result in zip(groups, stats, strict=True):
        members = sorted(group)
        identity = dict(graph_id=graph_id, members=members, config_hash=config_hash)
        group_id = canonical_id('relationship_community', identity)
        member_rows.append(dict(community_id=group_id, members=members, graph_id=graph_id, scope=scope))
        stable_rows.append(dict(community_id=group_id, members=members, **result))
    return groups, member_rows, stable_rows


def discover_communities(features, scores, references, protocol, settings):
    cfg = config(protocol)
    require_inputs(protocol, features, scores, references)
    if version('networkx') != '3.6':
        raise ValueError('Graph runtime does not match lock')
    if cfg['version'] == 2:
        from fraud_buster.investigations.graph_progress import checkpointed_discovery
        return checkpointed_discovery(features, scores, references, protocol, settings)
    graphs, memberships, stability, history = [], [], [], {}
    with TemporaryDirectory(dir=settings['build_root']) as folder:
        with engine(settings, Path(folder)) as db:
            sources = family_sources(db, features['payload']['edge_partitions'])
            for selection in selection_cohorts(scores):
                source = sources.get(selection['family'], _EMPTY_EDGES)
                descriptor, over_budget = observed_graph(db, source, features['manifest_id'], selection, cfg)
                if over_budget is not None:
                    coverage = dict(scope='requested_complete_one_hop_neighborhood', metrics=over_budget)
                    return make_manifest('communities', protocol, None, coverage, state='blocked', reasons=['blocked_graph_budget'])
                graphs.append(store_json(descriptor, settings))
                graph_id, scope = descriptor['graph_id'], descriptor['scope']
                family, month = scope['family'], month_index(scope['service_month'])
                previous = history.get(family, [])
                if previous and month != previous[-1][0] + 1:
                    previous = []
                groups, member_rows, stable_rows = analyze_graph(
                    descriptor, cfg['seed'], protocol['config_hash'], [groups for _, groups in previous])
                memberships.append(store_json(dict(graph_id=graph_id, scope=scope, communities=member_rows), settings))
                stability.append(store_json(dict(graph_id=graph_id, scope=scope, communities=stable_rows), settings))
                history[family] = (previous + [(month, groups)])[-2:]
    payload = dict(graphs=graphs, memberships=memberships, stability=stability)
    return make_manifest('communities', protocol, payload,
                         inputs=[features['manifest_id'], scores['manifest_id'], references['manifest_id']],
                         artifacts=graphs + memberships + stability)
