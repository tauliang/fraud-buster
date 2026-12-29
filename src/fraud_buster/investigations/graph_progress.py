"""Version 2 graph execution. Persist exact scopes without changing the v1 study."""

from importlib.metadata import version
import os
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic

import duckdb
import pyarrow as pa

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.detection.growth import month_index
from fraud_buster.investigations.checkpoints import (
    commit_unit,
    execution_policy_id,
    load_unit,
)
from fraud_buster.investigations.cohort_io import family_sources
from fraud_buster.investigations.communities import (
    _EMPTY_EDGES,
    SPILL_EDGE_LIMIT,
    SPILL_NODE_LIMIT,
    analyze_graph,
    observed_graph,
)
from fraud_buster.investigations.contracts import Settings, make_manifest
from fraud_buster.investigations.io import engine, load_json, process_rss, store_json
from fraud_buster.investigations.selections import selection_cohorts


class BoundedFile:
    """Limit the per-scope Arrow file, including the footer, before writing."""

    closed = False

    def __init__(self, stream, limit):
        self.stream = stream
        self.limit = limit

    def write(self, data):
        if self.stream.tell() + len(data) > self.limit:
            raise ValueError("graph_disk_budget")
        return self.stream.write(data)


def spill_edges(db, ordered, expected, scratch, disk_bytes, metrics):
    """Stream the induced rows to disk and collapse undirected pairs in DuckDB.

    Arrow preserves the original column order and numeric types. Only the bounded
    final descriptor and its analytical graph are Python objects.
    """
    with TemporaryDirectory(dir=scratch) as folder:
        path = Path(folder) / "observations.arrow"
        batches = db.execute(ordered).to_arrow_reader(1024)
        with path.open("xb") as stream:
            with pa.ipc.new_file(
                BoundedFile(stream, disk_bytes), batches.schema
            ) as writer:
                for batch in batches:
                    writer.write_batch(batch)
        if metrics is not None:
            metrics["arrow_bytes"] = path.stat().st_size
        with pa.memory_map(str(path), "r") as backing:
            observations = pa.ipc.open_file(backing).read_all()
            if len(observations) != expected:
                raise ValueError("graph_spill_count_mismatch")
            db.register("graph_observations", observations)
            try:
                pairs = db.execute("""
                    SELECT least(source_npi,target_npi), greatest(source_npi,target_npi),
                           sum(released_lines)
                    FROM graph_observations WHERE source_npi <> target_npi
                    GROUP BY 1,2""").fetchall()
                return observations.to_pylist(), {
                    (a, b): lines for a, b, lines in pairs
                }
            finally:
                db.unregister("graph_observations")


def _scope(selection):
    return selection["family"], selection["service_month"]


def _key(context, settings, selection, prior):
    cfg = context["config"]
    return dict(
        stage="communities_v2",
        family=selection["family"],
        month=selection["service_month"],
        config_hash=context["config_hash"],
        protocol_id=context["protocol_id"],
        predecessor_ids=[
            *context["inputs"],
            canonical_id(
                "graph_window",
                dict(selection=selection, previous=[digest for digest, _ in prior]),
            ),
        ],
        source_commit=cfg["transform_commit"],
        dependency_lock_hash=cfg["dependency_lock_hash"],
        model_lock_hash=canonical_id(
            "community_runtime", {"networkx": version("networkx")}
        ),
        execution_policy_hash=execution_policy_id(settings),
    )


def _read_scope(result, selection, feature_id, config_hash):
    """Validate checkpoint relationships as well as the artifact checksums."""
    if result["status"] != "complete" or set(result["artifacts"]) != {
        "graphs",
        "memberships",
        "stability",
    }:
        raise ValueError("Invalid community checkpoint")
    if any(len(items) != 1 for items in result["artifacts"].values()):
        raise ValueError("Unexpected scope artifact count")
    graph, members, sensitivity = [
        load_json(result["artifacts"][k][0])
        for k in ("graphs", "memberships", "stability")
    ]
    counts = result["counts"]
    if (
        counts["nodes"] != len(graph["nodes"])
        or counts["observed"] != len(graph["directed_edges"])
        or counts["analytical"] != len(graph["analytical_edges"])
        or counts["groups"] != len(members["communities"])
        or "arrow_bytes" not in counts
    ):
        raise ValueError("Graph checkpoint totals differ")
    graph_id = graph.pop("graph_id")
    if (
        graph_id != canonical_id("observed_graph", graph)
        or graph["source_feature_manifest"] != feature_id
        or graph["seeds"] != sorted({row["billing_npi"] for row in selection["seeds"]})
        or _scope(graph["scope"]) != _scope(selection)
        or any(
            item["scope"] != graph["scope"] or item["graph_id"] != graph_id
            for item in (members, sensitivity)
        )
    ):
        raise ValueError("Community checkpoint scope differs")
    groups = []
    for group, stats in zip(
        members["communities"], sensitivity["communities"], strict=True
    ):
        identity = dict(
            graph_id=graph_id, members=group["members"], config_hash=config_hash
        )
        if (
            canonical_id("relationship_community", identity) != group["community_id"]
            or group["graph_id"] != graph_id
            or group["scope"] != graph["scope"]
            or stats["community_id"] != group["community_id"]
            or stats["members"] != group["members"]
        ):
            raise ValueError("Community checkpoint membership differs")
        groups.append(group["members"])
    if sorted(n for group in groups for n in group) != graph["nodes"]:
        raise ValueError("Incomplete membership coverage")
    return groups


def _unit(db, source, selection, context, settings, work, prior, deadline, policy):
    key = _key(context, settings, selection, prior)
    result = load_unit(key, settings)
    if result is not None:
        groups = _read_scope(
            result, selection, context["feature_id"], context["config_hash"]
        )
        return result, groups, True

    cfg = context["config"]
    counts = {"arrow_bytes": 0}
    descriptor, over = observed_graph(
        db,
        source,
        context["feature_id"],
        selection,
        cfg,
        scratch=work,
        disk_bytes=policy["arrow_limit_bytes"],
        metrics=counts,
    )
    if over:
        raise ValueError("graph_size_budget")
    _, members, stability = analyze_graph(
        descriptor, cfg["seed"], context["config_hash"], [groups for _, groups in prior]
    )
    if monotonic() >= deadline or process_rss() > policy["rss_limit_bytes"]:
        raise ValueError("graph_runtime_budget")
    common = dict(graph_id=descriptor["graph_id"], scope=descriptor["scope"])
    values = dict(
        graphs=descriptor,
        memberships=common | dict(communities=members),
        stability=common | dict(communities=stability),
    )
    output = {k: [store_json(v, settings)] for k, v in values.items()}
    if any(items[0]["bytes"] > 64 * 1024**2 for items in output.values()):
        raise ValueError("graph_artifact_budget")
    counts.update(
        nodes=len(descriptor["nodes"]),
        observed=len(descriptor["directed_edges"]),
        analytical=len(descriptor["analytical_edges"]),
        groups=len(members),
    )
    result = commit_unit(
        key, dict(status="complete", artifacts=output, counts=counts), settings
    )
    return result, [row["members"] for row in members], False


def _save(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(canonical_json(data))
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def run_scopes(context, settings, selections, edges):
    """One in-flight graph. Record the entire schedule before dispatching work.

    Progress is diagnostic. A restart always reconstructs the plan and verifies
    each checkpoint against the current source, settings and two prior months.
    """
    s = Settings.model_validate(settings)
    if context["config"]["version"] != 2 or version("networkx") != "3.6":
        raise ValueError("Expected graph policy v2 and the locked NetworkX release")
    policy = dict(
        version=2,
        workers=1,
        max_nodes=SPILL_NODE_LIMIT,
        max_observations=SPILL_EDGE_LIMIT,
        spill_mb=s.spill_mb,
        sql_threads=s.threads,
        sql_memory_mb=s.memory_mb,
        timeout_seconds=s.timeout_seconds,
        rss_limit_bytes=8 * 1024**3,
        arrow_limit_bytes=min(s.spill_mb * 500000, 64 * 1024**2),
    )
    deadline = monotonic() + s.timeout_seconds
    plan = [_scope(c) for c in selections()]
    if sorted(set(plan)) != plan:
        raise ValueError("Expected unique ordered scopes")
    token = canonical_id(
        "graph_schedule", dict(context=context, execution=execution_policy_id(settings))
    )
    path = Path(s.build_root) / f"graph-{token}.json"
    # A supervisor kill leaves this complete list and all atomic unit receipts intact.
    pending = [dict(family=f, service_month=m, reason="pending") for f, m in plan]
    _save(path, dict(schedule=token, unresolved=pending))
    failed = []
    output = dict(graphs=[], memberships=[], stability=[])
    stats = dict(reused=0, spilled=0, peak_arrow_bytes=0)
    history = []
    previous = None
    with TemporaryDirectory(dir=s.build_root) as folder:
        work = Path(folder)
        with engine(settings, work) as db:
            sql_spill = s.spill_mb * 1000000 - policy["arrow_limit_bytes"]
            db.execute(f"SET max_temp_directory_size='{sql_spill}B'")
            sources = family_sources(db, edges)
            for i, c in enumerate(selections()):
                family, month = _scope(c)
                if (family, month) != plan[i]:
                    raise ValueError("Graph source order changed")
                if monotonic() >= deadline or process_rss() > policy["rss_limit_bytes"]:
                    failed.extend(pending[i:])
                    break
                if previous != (family, month_index(month) - 1):
                    history = []
                previous = family, month_index(month)
                try:
                    if history is None:
                        raise ValueError("missing_graph_history")
                    result, groups, reused = _unit(
                        db,
                        sources.get(family, _EMPTY_EDGES),
                        c,
                        context,
                        settings,
                        work,
                        history,
                        deadline,
                        policy,
                    )
                except KeyboardInterrupt:
                    _save(
                        path,
                        dict(
                            schedule=token,
                            policy=policy,
                            expected=len(plan),
                            completed=len(output["graphs"]),
                            unresolved=failed + pending[i:],
                            **stats,
                        ),
                    )
                    raise
                except (
                    IntegrityFailure,
                    ValueError,
                    KeyError,
                    IndexError,
                    TypeError,
                    OSError,
                    duckdb.Error,
                ) as err:
                    # Never interpolate arbitrary data or private paths into failure codes.
                    code = (
                        str(err)
                        if str(err)
                        in {
                            "missing_graph_history",
                            "graph_size_budget",
                            "graph_runtime_budget",
                            "graph_disk_budget",
                            "graph_artifact_budget",
                        }
                        else "graph_unit_failed"
                    )
                    failed.append(pending[i] | dict(reason=code))
                    history = None
                    continue
                for kind in output:
                    output[kind].append(result["artifacts"][kind][0])
                history = (history + [(output["memberships"][-1]["sha256"], groups)])[
                    -2:
                ]
                stats["reused"] += int(reused)
                size = result["counts"]["arrow_bytes"]
                stats["spilled"] += int(size > 0)
                stats["peak_arrow_bytes"] = max(stats["peak_arrow_bytes"], size)
    completed = len(output["graphs"])
    if completed + len(failed) != len(plan):
        raise ValueError("Graph scope coverage differs")
    record = dict(
        schedule=token,
        policy=policy,
        expected=len(plan),
        completed=completed,
        unresolved=failed,
        **stats,
    )
    _save(path, record)
    return (None if failed else output), record


def checkpointed_discovery(features, scores, references, protocol, settings):
    context = dict(
        config=protocol["payload"]["config"],
        config_hash=protocol["config_hash"],
        protocol_id=protocol["manifest_id"],
        feature_id=features["manifest_id"],
        inputs=[a["manifest_id"] for a in (features, scores, references)],
    )
    payload, record = run_scopes(
        context,
        settings,
        lambda: selection_cohorts(scores),
        features["payload"]["edge_partitions"],
    )
    coverage = dict(
        scope="requested_complete_one_hop_neighborhood",
        expected_partitions=record["expected"],
        completed_partitions=record["completed"],
        failed_partitions=len(record["unresolved"]),
        metrics=dict(spilled_scopes=record["spilled"]),
    )
    if payload is None:
        return make_manifest(
            "communities",
            protocol,
            None,
            coverage,
            inputs=context["inputs"],
            state="blocked",
            reasons=["unresolved_graph_scopes"],
        )
    return make_manifest(
        "communities",
        protocol,
        payload,
        coverage,
        inputs=context["inputs"],
        artifacts=payload["graphs"] + payload["memberships"] + payload["stability"],
    )
