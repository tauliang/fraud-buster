"""Read-only checks on an already authorized, reconciled investigation snapshot."""

from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta

import networkx as nx
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fraud_buster.investigations.curation import _valid_npi
from fraud_buster.investigations.graph_stability import jaccard
from fraud_buster.investigations.io import load_json


def _adjacent(connection, item, month):
    """Compare only snapshots in the same release with exactly the authorized scopes."""
    bundle = item["bundle"]
    scope = bundle["assessment"]["scope"] | {"service_month": month}
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute(
            """
            SELECT s.payload->'assessment'->'members' AS members
            FROM investigation_snapshot s
            WHERE s.run_id=(SELECT run_id FROM investigation_snapshot WHERE snapshot_id=%s)
                AND s.payload->'required_scopes'=%s::jsonb
                AND s.payload->'assessment'->'scope'=%s::jsonb
                AND s.payload->'graph'->'complete_one_hop'='true'::jsonb
                AND s.payload->'assessment'->'members' ?| %s::text[]
            """,
            (
                item["snapshot_id"],
                Jsonb(bundle["required_scopes"]),
                Jsonb(scope),
                bundle["assessment"]["members"],
            ),
        )
        return [set(row["members"]) for row in cursor]


def membership_change(members, previous):
    """Ignore partition labels. A tied match cannot explain who joined or left."""
    scores = [(jaccard(members, group), group) for group in previous]
    best = max((score for score, _ in scores), default=0)
    matches = [group for score, group in scores if score == best]
    if not best or len(matches) != 1:
        return None
    prior = matches[0]
    return dict(
        jaccard=best,
        retained=sorted(members & prior),
        entered=sorted(members - prior),
        left=sorted(prior - members),
    )


def volume_test(members, edges):
    """Remove one highest incident line-volume member from the observed group."""
    network = nx.Graph()
    network.add_nodes_from(members)
    volume = Counter()
    for edge in edges:
        a, b = edge["source_npi"], edge["target_npi"]
        if a != b and a in members and b in members:
            network.add_edge(a, b)
            volume[a] += edge["released_lines"]
            volume[b] += edge["released_lines"]
    if len(members) < 3 or not volume:
        return None
    hub = max(sorted(volume), key=volume.get)
    before = max(map(len, nx.connected_components(network)))
    network.remove_node(hub)
    return dict(
        hub=hub,
        share=2 * volume[hub] / sum(volume.values()),
        ties=sum(v == volume[hub] for v in volume.values()),
        largest_before=before,
        largest_after=max(map(len, nx.connected_components(network))),
        remaining_pairs=network.number_of_edges(),
    )


def _references(bundle):
    """Only the pinned, curator-qualified organization output can supply direct facts."""
    limit = 8 * 1024**2
    try:
        if bundle["lineage"]["bytes"] > limit:
            return None
        lineage = load_json(bundle["lineage"])
        cfg = lineage["protocol"]["payload"]["config"]
        if not any(ref["kind"] == "organization" for ref in cfg["references"]):
            return None
        refs = next(stage for stage in lineage["inputs"] if stage["stage"] == "references")
        artifact = refs["payload"]["identity_facts"][-1]
        if artifact["bytes"] > limit or artifact not in refs["artifacts"]:
            return None
        groups = load_json(artifact)
        if (
            groups["version"] != 2
            or groups["scope"] != "retrospective_study_window_grouping"
            or not groups["curator_key_fingerprint"]
        ):
            return None
        trusted = {key for group in groups["groups"] for key in group["evidence_ids"]}
        return cfg["as_of"], groups["evidence"], trusted
    except (OSError, ValueError, TypeError, IndexError, KeyError, StopIteration):
        return None


def _affiliations(references, month, pairs):
    """Project direct facts only. No transitive links, quotes or unrelated identities."""
    result = defaultdict(list)
    if references is None:
        return result
    cutoff, facts, trusted = references
    first = date.fromisoformat(month + "-01")
    last = first.replace(day=monthrange(first.year, first.month)[1])
    for fact in facts:
        pair = frozenset((fact["npi_a"], fact["npi_b"]))
        if (
            pair not in pairs
            or fact["match_basis"] != "exact_npi"
            or fact["program"] != "Medicaid"
            or "billing" not in fact["roles"]
            or fact["known_at"] > cutoff
        ):
            continue
        end = fact["end"] or "9999-12-31"
        if end <= first.isoformat():
            state = "expired"
        elif fact["start"] > last.isoformat():
            state = "not_yet_effective"
        elif fact["status"] != "documented" or fact["fact_id"] not in trusted:
            state = "disputed_or_unresolved"
        elif fact["start"] > first.isoformat() or end <= last.isoformat():
            state = "partial_month"
        else:
            state = "verified_for_month"
        result[pair].append(
            dict(
                status=state,
                relationship=fact["relationship"],
                start=fact["start"],
                end=fact["end"],
                known_at=fact["known_at"],
                publisher=fact["publisher"],
                document_sha256=fact["document"]["sha256"],
            )
        )
    return result


def network_context(connection, item, db, source):
    """Use all published edges and current-month scoped rows, never a UI preview."""
    bundle = item["bundle"]
    assessment, graph = bundle["assessment"], bundle["graph"]
    members = set(assessment["members"])
    month = assessment["scope"]["service_month"]
    prior = (date.fromisoformat(month + "-01") - timedelta(days=1)).isoformat()[:7]
    valid = _valid_npi("servicing_npi")
    total, known = db.execute(
        f"""
        SELECT coalesce(sum(released_lines),0), coalesce(sum(released_lines) FILTER (WHERE {valid}),0)
        FROM {source} WHERE service_month=?""",
        [month],
    ).fetchone()
    result = dict(
        program=bundle["scope"]["program"],
        prior_month=prior,
        change=None,
        hub_test=None,
        total_lines=total,
        usable_lines=known,
        source_sha256=bundle["sources"][0]["sha256"],
        independent_members=assessment.get("corroborated_members", []),
        affiliations_available=False,
        connections=[],
        blocked=None,
    )
    if not graph["complete_one_hop"] or not members <= set(graph["nodes"]):
        return result | {"blocked": "incomplete_one_hop_graph"}
    if not known:
        return result | {"blocked": "no_usable_servicing_lines"}

    # The scoped map can also contain boundary cells outside the induced graph.
    cells = db.execute(
        f"""
        SELECT billing_npi,servicing_npi,hcpcs,sum(released_lines),count(*),min(source_row_id)
        FROM {source} WHERE service_month=? AND billing_npi IN (SELECT unnest(?))
        AND servicing_npi IN (SELECT unnest(?)) AND {valid} GROUP BY 1,2,3
    """,
        [month, graph["nodes"], graph["nodes"]],
    ).fetchall()
    sources = {(a, b, code): (lines, count, row_id) for a, b, code, lines, count, row_id in cells}
    weights = {frozenset((e["source"], e["target"])): e["weight"] for e in graph["analytical_edges"]}
    refs = _references(bundle)
    result["affiliations_available"] = refs is not None
    facts = _affiliations(refs, month, weights)
    for index, edge in enumerate(graph["directed_edges"]):
        a, b = edge["source_npi"], edge["target_npi"]
        pair = frozenset((a, b))
        lines, count, row_id = sources.get((a, b, edge["hcpcs"]), (None, 0, None))
        agrees = (
            edge["edge_type"] == "observed_role_cooccurrence"
            and edge["service_month"] == month
            and lines == edge["released_lines"]
            and count == edge["original_cells"]
            and (a == b or pair in weights)
        )
        if not agrees:
            result["blocked"] = "unreconciled_connection"
        result["connections"].append(
            dict(
                edge_index=index,
                weight=weights.get(pair),
                source_row_id=row_id,
                source_lines=lines,
                source_count=count,
                reconciled=agrees,
                affiliations=facts.get(pair, []),
            )
        )
    if not result["blocked"]:
        result["hub_test"] = volume_test(members, graph["directed_edges"])
        result["change"] = membership_change(members, _adjacent(connection, item, prior))
    return result
