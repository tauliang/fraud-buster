"""The graph policy must preserve every observation under restart and resource limits."""

from copy import deepcopy
import json
from pathlib import Path

import duckdb
import pytest

from fraud_buster.investigations import (
    graph_progress as progress,
    graph_replay as replay,
)
from fraud_buster.investigations.campaign import run_investigation
from fraud_buster.investigations.communities import discover_communities, observed_graph
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.investigations.io import load_json, store_json
from fraud_buster.investigations.selections import selection_cohorts
from test_communities import graph_inputs


def _fixture(env, **config):
    env["protocol"] = env["prepare"](version=2, **config)
    return graph_inputs(env, ("b", "isolated"), reverse_lines=60)


def _run(env, inputs):
    return discover_communities(*inputs, env["protocol"], env["settings"])


def _record(env):
    path = max(
        Path(env["settings"]["build_root"]).glob("graph-*.json"),
        key=lambda p: p.stat().st_mtime_ns,
    )
    return json.loads(path.read_text())


def _normalized(manifest):
    output = []
    for g, m, s in zip(
        *(manifest["payload"][k] for k in ("graphs", "memberships", "stability")),
        strict=True,
    ):
        graph, members, stats = map(load_json, (g, m, s))
        # The feature and protocol identities necessarily differ between v1 and v2.
        graph.pop("source_feature_manifest")
        graph.pop("graph_id")
        groups = [row["members"] for row in members["communities"]]
        metrics = stats["communities"]
        for row in metrics:
            row.pop("community_id")
        output.append((graph, groups, metrics))
    return output


@pytest.mark.parametrize("limit,edge_limit,expected", [(3, 3, 0), (2, 3, 3), (3, 2, 3)])
def test_exact_boundary_and_overflow_match_v1_including_stability(
    investigation_env, limit, edge_limit, expected
):
    e = investigation_env
    v1 = e["protocol"]
    baseline = _run(e, graph_inputs(e, ("b", "isolated"), reverse_lines=60))
    items = _fixture(e, max_graph_nodes=limit, max_graph_edges=edge_limit)
    current = _run(e, items)
    assert (
        current["state"] == "complete"
        and current["coverage"]["metrics"]["spilled_scopes"] == expected
    )
    assert _normalized(current) == _normalized(baseline)
    assert _record(e)["spilled"] == expected
    assert _record(e)["reused"] == 0
    assert _run(e, items) == current
    assert _record(e)["reused"] == 3
    assert e["prepare"]() == v1


def test_restart_preserves_finished_month_and_recomputes_missing_work(
    investigation_env, monkeypatch
):
    e = investigation_env
    items = _fixture(e, max_graph_nodes=1)
    analyze = progress.analyze_graph

    def interrupt(descriptor, *args):
        if descriptor["scope"]["service_month"] == "2022-02":
            raise KeyboardInterrupt
        return analyze(descriptor, *args)

    with monkeypatch.context() as patch:
        patch.setattr(progress, "analyze_graph", interrupt)
        with pytest.raises(KeyboardInterrupt):
            _run(e, items)
    assert [row["service_month"] for row in _record(e)["unresolved"]] == [
        "2022-02",
        "2022-03",
    ]
    restored = _run(e, items)
    assert restored["state"] == "complete" and _record(e)["reused"] == 1
    assert _normalized(restored)[-1][2][0]["persistent_months"] == 3
    # Same input, new worker policy cannot reuse the prior unit.
    e["settings"]["threads"] = 1
    assert _run(e, items) == restored
    assert _record(e)["reused"] == 0


def test_corrupt_middle_scope_blocks_dependent_month_but_keeps_other_family(
    investigation_env,
):
    e = investigation_env
    f, s, r = _fixture(e, max_graph_nodes=1)
    extra = store_json(
        dict(family="other", service_month="2022-03", seeds=[{"billing_npi": "solo"}]),
        e["settings"],
    )
    s = make_manifest(
        "scores",
        e["protocol"],
        s["payload"] | dict(selection=s["payload"]["selection"] + [extra]),
    )
    assert _run(e, (f, s, r))["state"] == "complete"
    root = Path(e["settings"]["build_root"]) / "investigation-checkpoints-v1"
    target = next(
        p
        for p in root.glob("*.json")
        if json.loads(p.read_text())["key"]["month"] == "2022-02"
    )
    target.write_bytes(b"corrupt")
    blocked = _run(e, (f, s, r))
    assert blocked["state"] == "blocked" and blocked["payload"] is None
    assert blocked["coverage"]["expected_partitions"] == 4
    assert blocked["coverage"]["completed_partitions"] == 2
    assert _record(e)["reused"] == 2
    assert _record(e)["unresolved"] == [
        dict(family="family", service_month="2022-02", reason="graph_unit_failed"),
        dict(family="family", service_month="2022-03", reason="missing_graph_history"),
    ]


def test_oversize_or_memory_exhaustion_is_never_a_clean_result(
    investigation_env, monkeypatch
):
    e = investigation_env
    items = _fixture(e, max_graph_nodes=1)
    with monkeypatch.context() as patch:
        patch.setattr(progress, "process_rss", lambda: 9 * 1024**3)
        assert _run(e, items)["state"] == "blocked"
        assert len(_record(e)["unresolved"]) == 3
    f, _, r = items
    selection = store_json(
        dict(
            family="family",
            service_month="2022-03",
            seeds=[{"billing_npi": str(i)} for i in range(25001)],
        ),
        e["settings"],
    )
    s = make_manifest(
        "scores",
        e["protocol"],
        dict(model_artifacts=[], score_partitions=[], selection=[selection]),
    )
    assert _run(e, (f, s, r))["state"] == "blocked"
    assert _record(e)["unresolved"][0]["reason"] == "graph_size_budget"


def test_disk_quota_cleanup_and_high_degree_hub(tmp_path):
    with duckdb.connect() as db:
        sql = "SELECT 'hub' source_npi, i::VARCHAR target_npi, 1 released_lines FROM range(10450) t(i)"
        with pytest.raises(ValueError, match="graph_disk_budget"):
            progress.spill_edges(db, sql, 10450, tmp_path, 16, {})
        with pytest.raises(ValueError, match="graph_spill_count_mismatch"):
            progress.spill_edges(db, sql, 1, tmp_path, 1024**2, {})
        assert not list(tmp_path.iterdir())
        cohort = dict(
            family="F", service_month="2022-01", seeds=[dict(billing_npi="hub")]
        )
        source = (
            f"(SELECT *, 'F' AS family,'C' hcpcs,'2022-01' service_month FROM ({sql}))"
        )
        cfg = dict(version=1, max_graph_nodes=10000, max_graph_edges=100000)
        assert observed_graph(db, source, "test", cohort, cfg)[1] == dict(
            requested_nodes=10451, requested_edges=10450
        )
        graph, _ = observed_graph(
            db, source, "test", cohort, cfg | dict(version=2), scratch=tmp_path
        )
    assert len(graph["nodes"]) == 10451
    assert graph["boundary"]["hub"] == dict(
        global_neighbors=10450, external_neighbors=0
    )
    assert len(graph["directed_edges"]) == len(graph["analytical_edges"]) == 10450
    assert not list(tmp_path.iterdir())


def test_real_campaign_entry_point_uses_durable_progress(investigation_env):
    e = investigation_env
    p = e["prepare"](version=2, max_graph_nodes=1)
    result = run_investigation(p["payload"]["config"], e["settings"])
    assert result["state"] == "complete"
    assert _record(e)["spilled"] > 0
    assert not _record(e)["unresolved"]


def test_replay_verifies_pins_and_computes_only_selected_window(
    investigation_env, monkeypatch, tmp_path
):
    e = investigation_env
    e["protocol"] = e["prepare"](max_graph_nodes=1)
    f, s, _ = graph_inputs(e, ("b", "isolated"), reverse_lines=60)
    cohorts = list(selection_cohorts(s))
    target = store_json(dict(cohorts=([{}] * 16) + cohorts), e["settings"])
    s = make_manifest(
        "scores", e["protocol"], s["payload"] | dict(selection=[target] * 306)
    )
    for manifest in (f, s, e["protocol"]):
        stage = manifest["stage"]
        (tmp_path / "build_root" / f"{stage}-{replay.PROTOCOL}.json").write_text(
            json.dumps(manifest)
        )
    with pytest.raises(ValueError, match="requires the frozen"):
        replay._inputs(tmp_path)
    monkeypatch.setattr(
        replay, "PINS", {a["stage"]: a["manifest_id"] for a in (e["protocol"], f, s)}
    )
    with pytest.raises(ValueError, match="did not reproduce"):
        replay._benchmark(tmp_path, e["settings"])
    monkeypatch.setattr(
        replay, "BLOCKED_REQUEST", dict(requested_nodes=3, requested_edges=3)
    )

    def direct(fn, args, **kw):
        kw["metrics"].update(peak_rss_bytes=1, elapsed_seconds=2)
        return fn(*args)

    monkeypatch.setattr(replay, "run_supervised", direct)
    with pytest.raises(ValueError, match="separate"):
        replay.replay(tmp_path, tmp_path / "sub")
    replay_source = tmp_path / "source"
    replay_source.mkdir()
    (replay_source / "build_root").mkdir()
    for original in (tmp_path / "build_root").glob("*.json"):
        (replay_source / "build_root" / original.name).write_bytes(
            original.read_bytes()
        )
    report = replay.replay(replay_source, tmp_path / "analysis")
    assert (
        report["counts"]["isolated_seeds"] == 1 and report["counts"]["collapsed"] == 1
    )
    assert (
        report["counts"]["analytical_edges"] == 1
        and report["progress"]["completed"] == 3
    )
    assert (
        report["output_id"] == replay._benchmark(tmp_path, e["settings"])["output_id"]
    )
    monkeypatch.setattr(replay, "verify_artifact", lambda _: False)
    with pytest.raises(ValueError, match="edge integrity"):
        replay._inputs(tmp_path)


def test_reconciliation_detects_weight_and_membership_tampering(investigation_env):
    e = investigation_env
    res = _run(e, _fixture(e, max_graph_nodes=2))
    g, m, s = [
        load_json(res["payload"][k][0]) for k in ("graphs", "memberships", "stability")
    ]
    assert replay.reconcile(g, m, s)["boundary_edges"] == 2
    bad = deepcopy(g)
    bad["analytical_edges"][0]["weight"] += 0.1
    with pytest.raises(ValueError, match="weight"):
        replay.reconcile(bad, m, s)
    m["communities"].pop()
    with pytest.raises(ValueError, match="coverage"):
        replay.reconcile(g, m, s)


def test_scope_rejects_valid_files_with_inconsistent_manifest_references(
    investigation_env,
):
    e = investigation_env
    f, s, r = _fixture(e, max_graph_nodes=1)
    result = _run(e, (f, s, r))
    key = e["protocol"]["config_hash"]
    selection = next(selection_cohorts(s))
    ctx = dict(
        config=e["protocol"]["payload"]["config"],
        inputs=[v["manifest_id"] for v in (f, s, r)],
        protocol_id=e["protocol"]["manifest_id"],
        config_hash=key,
    )
    first = progress.load_unit(
        progress._key(ctx, e["settings"], selection, []), e["settings"]
    )

    def read(unit):
        return progress._read_scope(unit, selection, f["manifest_id"], key)

    with pytest.raises(ValueError, match="Invalid community"):
        read(first | dict(status="blocked"))
    bad = deepcopy(first)
    bad["artifacts"]["graphs"].append(result["payload"]["graphs"][1])
    with pytest.raises(ValueError, match="artifact count"):
        read(bad)
    bad = deepcopy(first)
    bad["counts"]["observed"] += 1
    with pytest.raises(ValueError, match="totals"):
        read(bad)
    bad = deepcopy(first)
    bad["artifacts"]["stability"] = [result["payload"]["stability"][1]]
    with pytest.raises(ValueError, match="scope"):
        read(bad)
    bad = deepcopy(first)
    stable = load_json(first["artifacts"]["stability"][0])
    stable["communities"][0]["members"] = []
    bad["artifacts"]["stability"] = [store_json(stable, e["settings"])]
    with pytest.raises(ValueError, match="membership"):
        read(bad)
