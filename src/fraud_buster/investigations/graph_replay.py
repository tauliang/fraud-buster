"""Protected single-neighborhood benchmark. Does not produce a campaign manifest."""

import argparse
from collections import defaultdict
import json
from math import sqrt, isclose
from pathlib import Path
from time import monotonic

from fraud_buster.contracts.identity import canonical_id
from fraud_buster.investigations.communities import observed_graph
from fraud_buster.investigations.contracts import validate_manifest
from fraud_buster.investigations.execution import run_supervised
from fraud_buster.investigations.graph_progress import run_scopes
from fraud_buster.investigations.io import (
    digest,
    engine,
    load_json,
    parquet_sql,
    literal,
)
from fraud_buster.storage.artifacts import verify_artifact

BLOCKED_REQUEST = dict(requested_nodes=10335, requested_edges=10590)
PROTOCOL = "e9af82f52eef7ba7a3b6e2d4fce5a6a533734f943c4fa02dd5c6ad33834f65ae"
PINS = dict(
    protocol=PROTOCOL,
    features="582b562e7d04101fd74cde3126b106045d3890ef7dd67c00d3fdcf24dd576772",
    scores="b392568e0ffb6a12ab983486295749c58b4c755dd82875c283ca32e894b912a0",
)


def _inputs(root):
    pinned = {}
    for stage, expected in PINS.items():
        path = root / "build_root" / f"{stage}-{PROTOCOL}.json"
        value = validate_manifest(json.loads(path.read_bytes()))
        if value["manifest_id"] != expected:
            raise ValueError("Replay requires the frozen December 10 inputs")
        pinned[stage] = value["payload"]
    # Position within the frozen, chronologically ordered score inventory.
    # Include both preceding months for the unmodified stability evaluation.
    chunk = pinned["scores"]["selection"][305]
    selections = load_json(chunk)["cohorts"][16:19]
    edges = pinned["features"]["edge_partitions"]
    if not all(verify_artifact(a) for a in edges):
        raise ValueError("Replay edge integrity failure")
    return pinned["protocol"]["config"], selections, edges


def reconcile(graph, memberships, stability):
    """Independent edge and member accounting for the replay receipt."""
    nodes = set(graph["nodes"])
    incident = set()
    loops = 0
    totals = defaultdict(int)
    for edge in graph["directed_edges"]:
        a, b = edge["source_npi"], edge["target_npi"]
        incident.update((a, b))
        if a == b:
            loops += 1
        else:
            totals[tuple(sorted((a, b)))] += edge["released_lines"]
    strengths = graph["analytical_strengths"]
    for edge in graph["analytical_edges"]:
        a, b = edge["source"], edge["target"]
        if not isclose(
            edge["weight"], totals.pop((a, b)) / sqrt(strengths[a] * strengths[b])
        ):
            raise ValueError("Analytical weight differs")
    groups = memberships["communities"]
    if (
        totals
        or nodes != incident | set(graph["seeds"])
        or set(graph["boundary"]) != nodes
        or sorted(n for group in groups for n in group["members"]) != graph["nodes"]
        or [g["community_id"] for g in groups]
        != [g["community_id"] for g in stability["communities"]]
    ):
        raise ValueError("Replay coverage differs")
    observed = len(graph["directed_edges"])
    analytical = len(graph["analytical_edges"])
    return dict(
        nodes=len(nodes),
        observed_edges=observed,
        analytical_edges=analytical,
        seeds=len(graph["seeds"]),
        isolated_seeds=len(set(graph["seeds"]) - incident),
        self_loops=loops,
        collapsed=observed - loops - analytical,
        boundary_edges=graph["external_edges"],
        communities=len(groups),
        stable=sum(row["stable"] for row in stability["communities"]),
    )


def _verify_boundary(graph, edges, settings):
    """Recount outside edges from the frozen input independently of the graph."""
    nodes = set(graph["nodes"])
    family, month = (literal(graph["scope"][k]) for k in ("family", "service_month"))
    neighbors = defaultdict(set)
    strengths = dict.fromkeys(nodes, 0)
    outside = 0
    with engine(settings, Path(settings["build_root"])) as db:
        cursor = db.execute(f"""SELECT source_npi,target_npi,released_lines
                FROM {parquet_sql(edges)} WHERE family={family} AND service_month={month}""")
        while rows := cursor.fetchmany(1024):
            for a, b, n in rows:
                outside += int((a in nodes) != (b in nodes))
                for node, other in [(a, b), (b, a)]:
                    if node in nodes:
                        neighbors[node].add(other)
                        if node != other:
                            strengths[node] += n
    boundary = {
        n: dict(
            global_neighbors=len(neighbors[n]),
            external_neighbors=len(neighbors[n] - nodes),
        )
        for n in nodes
    }
    if (
        outside != graph["external_edges"]
        or boundary != graph["boundary"]
        or strengths != graph["analytical_strengths"]
    ):
        raise ValueError("Replay boundary differs")


def _benchmark(root, settings):
    old, selections, edges = _inputs(root)
    with engine(settings, Path(settings["build_root"])) as db:
        _, prior = observed_graph(
            db, parquet_sql(edges), PINS["features"], selections[-1], old
        )
    if prior != BLOCKED_REQUEST:
        raise ValueError("Original blocked request did not reproduce")
    # This is a new graph experiment. Never relabel the historical manifests.
    implementation = {
        name: digest(Path(__file__).with_name(name + ".py"))
        for name in ("communities", "graph_stability", "graph_progress", "graph_replay")
    }
    experiment = dict(
        version=2,
        inputs=PINS,
        implementation=implementation,
        selection=canonical_id("benchmark_scopes", dict(selections=selections)),
    )
    cfg = old | dict(version=2)
    context = dict(
        config=cfg,
        config_hash=canonical_id("benchmark_config", cfg),
        protocol_id=canonical_id("network_benchmark", experiment),
        feature_id=PINS["features"],
        inputs=list(PINS.values()),
    )
    payload, record = run_scopes(context, settings, lambda: iter(selections), edges)
    if not payload or record["completed"] != 3:
        raise ValueError("Incomplete historical graph benchmark")
    graph, memberships, stability = (
        load_json(payload[k][-1]) for k in ("graphs", "memberships", "stability")
    )
    _verify_boundary(graph, edges, settings)
    counts = reconcile(graph, memberships, stability)
    if (counts["nodes"], counts["observed_edges"]) != (
        prior["requested_nodes"],
        prior["requested_edges"],
    ):
        raise ValueError("Requested scope count differs")
    outputs = {key: [a["sha256"] for a in items] for key, items in payload.items()}
    return dict(
        input_id=context["protocol_id"],
        output_id=canonical_id("benchmark_outputs", outputs),
        counts=counts,
        v1_blocked=prior,
        progress=record,
        scope="historical_graph_benchmark_only",
    )


def replay(root, work):
    if work.is_relative_to(root) or not root.is_dir():
        raise ValueError("Use a separate protected work directory")
    settings = dict(
        raw_root=str(root),
        build_root=str(work / "build"),
        artifact_root=str(work / "objects"),
        memory_mb=512,
        threads=2,
        spill_mb=512,
        timeout_seconds=600,
    )
    for name in ("build_root", "artifact_root"):
        Path(settings[name]).mkdir(mode=0o700, parents=True, exist_ok=True)
    metrics = {}
    result = run_supervised(
        _benchmark,
        (root, settings),
        deadline=monotonic() + settings["timeout_seconds"],
        work=work,
        metrics=metrics,
    )
    # The outer supervisor samples a different temp directory. Report only
    # measurements from the actual graph execution and avoid a false zero.
    return result | dict(
        resources=dict(
            peak_rss_bytes=metrics["peak_rss_bytes"],
            elapsed_seconds=metrics["elapsed_seconds"],
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--campaign-root", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    print(
        json.dumps(replay(args.campaign_root.resolve(), args.work.resolve()), indent=2)
    )
