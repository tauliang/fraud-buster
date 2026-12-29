"""Small synthetic campaigns with real hashes, Parquet files and source checks."""

import json

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.detection.growth import evaluate_growth, month_index, month_name
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.investigations.contracts import InvestigationConfig, make_manifest
from fraud_buster.investigations.io import store
from fraud_buster.playbook import thresholds as t
from fraud_buster.playbook.review import replay_growth

COMMIT = "c3fdb2c6d7c139550db3a7176ff209436d34a299"
RULE = resolve_rule("R001", dict(implementation_commit=COMMIT))
SOURCE = "d" * 64


def row(end, minimum, *, biller="biller-a", code="T1021", twice=40):
    return dict(
        service_month=end,
        billing_npi=biller,
        hcpcs=code,
        baseline_twice=float(twice),
        observation_id=f"{biller}/{code}/{end}",
        source_population_id=SOURCE,
        baseline_months=6,
        scoring_months=3,
        minimum_scoring_lines=minimum,
        eligibility="evaluable",
        period_status="preliminary_2024" if end >= "2024-01" else "primary_2018_2023",
    )


def campaign(tmp_path, monkeypatch, *, mutate=None):
    rows = [
        row("2021-12", 180),
        row("2022-01", 160),
        row("2022-02", 105),
        row("2022-03", 170),
        row("2022-04", 100),
        row("2022-03", 180, biller="biller-b"),
        row("2022-03", 180, code="T1022"),
        row("2024-01", 180),
        row("2021-09", 99),
        row("2021-10", 200) | dict(baseline_months=5, eligibility="not_evaluable_history"),
    ]
    saved = [r | dict(hypothesis="persistent_growth") for r in rows[:8]]
    if mutate:
        mutate(rows, saved)
    artifact = tmp_path / "artifact_root"
    artifact.mkdir()

    def persist(name, records):
        path = tmp_path / name
        pq.write_table(pa.Table.from_pylist(records), path)
        return [store(path, artifact)]

    files = dict(
        feature_partitions=persist("features", rows),
        rule_candidates=persist("saved", saved),
        edge_partitions=[],
    )
    cfg = InvestigationConfig(
        as_of="2026-10-20",
        transform_commit=COMMIT,
        dependency_lock_hash="e" * 64,
        sources=[dict(key="hcpcs", filename="synthetic", sha256=t.SOURCE_SHA256, bytes=1, rows=1)],
        references=[dict(kind="family", filename="ref", known_at="2026-02-09", sha256="a" * 64)],
    ).model_dump()
    protocol = make_manifest("protocol", cfg, dict(config=cfg))
    features = make_manifest("features", protocol, files, inputs=[SOURCE])
    build = tmp_path / "build_root"
    build.mkdir()
    monkeypatch.setattr(t.verify, "PROTOCOL", protocol["manifest_id"])
    monkeypatch.setattr(t.verify, "FEATURE_ID", features["manifest_id"])
    monkeypatch.setattr(t.verify, "PARTITIONS", 1)
    monkeypatch.setitem(t.verify.EXPECTED, "preliminary_windows", 1)
    monkeypatch.setattr(t, "EXPECTED_ELIGIBLE", 8)
    monkeypatch.setattr(t, "EXPECTED_TOTALS", {4: (7, 3, 2), 5: (6, 3, 2), 6: (5, 4, 2), 8: (4, 4, 2)})
    for stage in (protocol, features):
        (build / f"{stage['stage']}-{t.verify.PROTOCOL}.json").write_text(json.dumps(stage))
    return tmp_path


def test_replay_separates_versions_and_rebuilds_runs(tmp_path, monkeypatch, capsys):
    root = campaign(tmp_path, monkeypatch)
    replay = t.replay(root, rule=RULE)
    assert replay == t.replay(root)
    assert replay.summary["eligible"] == 8
    assert replay.summary["preliminary_windows_excluded"] == 1
    assert len(set(replay.versions.values())) == 4
    assert replay.release == t.SOURCE_SHA256 and replay.versions[4] == RULE["config_hash"]
    assert replay.runs[4][0].months == ("2021-12", "2022-01", "2022-02", "2022-03", "2022-04")
    assert replay.runs[6][0].months == ("2021-12", "2022-01")
    assert replay.runs[6][1].months == ("2022-03",)
    assert replay.runs[8][0].months == ("2021-12",)
    assert len(replay.runs[8]) == 4
    previous = None
    for k in t.CUTOFFS:
        identities = {obs for group in replay.runs[k] for obs in group.observation_ids}
        if previous is not None:
            assert identities < previous
        previous = identities
    assert t.main(["--root", str(root)]) == 0
    output = capsys.readouterr().out
    assert json.loads(output) == replay.summary
    for private in ("biller-a", "T1021", str(root)):
        assert private not in output and private not in repr(replay)
    assert len(replay.feature_paths) == 1
    with pytest.raises(TypeError):
        replay.versions[5] = "new"


@pytest.mark.parametrize("cutoff", t.CUTOFFS)
def test_batch_matches_registered_calendar_rule(cutoff, tmp_path, monkeypatch):
    # 30.5 median, including the smallest possible integer on either side
    # of a non-integral cutoff. Also test exact equality for every multiplier.
    cases = (
        [([30] * 6, [30 * cutoff + delta, 500, 500]) for delta in (0, 1)]
        + [([30] * 3 + [31] * 3, [500, (61 * cutoff) // 2 + delta, 500]) for delta in (0, 1)]
        + [([10] * 6, [500, 500, last]) for last in (99, 100, None)]
        + [
            ([None, 10, 10, 10, 10, 10], [500] * 3),
        ]
    )
    entries = []
    expected = []
    end = "2023-12"
    rule = resolve_rule("R001", dict(implementation_commit=COMMIT, ratio_multiplier=str(cutoff)))
    for i, (base, test) in enumerate(cases):
        counts = {month_name(month_index(end) - 8 + j): n for j, n in enumerate(base + test)}
        observed = evaluate_growth(counts, end, rule)
        values = sorted(n for n in base if n is not None)
        cols = [n for n in test if n is not None]
        record = row(end, min(cols), biller=f"subject-{i}", twice=sum(values[2:4]))
        if None in counts.values():
            record.update(
                eligibility="not_evaluable_history", baseline_months=len(values), scoring_months=len(cols)
            )
            assert observed["outcome"] == "not_evaluable"
        entries.append(record)
        if observed["outcome"] == "completed_with_signals":
            expected.append(record["billing_npi"])
    saved = [
        entry | dict(hypothesis="persistent_growth")
        for entry in entries
        if entry["eligibility"] == "evaluable"
        and entry["minimum_scoring_lines"] >= 100
        and entry["minimum_scoring_lines"] > 2 * entry["baseline_twice"]
    ]
    features, candidates = [str(tmp_path / f"{i}.parquet") for i in range(2)]
    pq.write_table(pa.Table.from_pylist(entries), features)
    pq.write_table(pa.Table.from_pylist(saved), candidates)
    monkeypatch.setattr(t, "EXPECTED_ELIGIBLE", 6)
    monkeypatch.setattr(t, "EXPECTED_TOTALS", {4: (len(saved), 0, 0)})
    monkeypatch.setitem(t.verify.EXPECTED, "preliminary_windows", 0)
    with duckdb.connect() as db:
        t._screen(db, [features], [candidates], [SOURCE])
        runs = t._runs(db, cutoff, rule["config_hash"])
    assert expected == ["subject-1", "subject-3", "subject-5"]
    assert [run.billing_npi for run in runs] == expected
    if cutoff != 4:
        with pytest.raises(ValueError, match="No matching batch predicate"):
            replay_growth(counts, end, rule)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda rows, saved: rows[0].update(baseline_twice=40.5),
        lambda rows, saved: rows[0].update(source_population_id="b" * 64),
        lambda rows, saved: rows[0].update(scoring_months=2),
        lambda rows, saved: saved[0].update(observation_id="replacement"),
        lambda rows, saved: saved.pop(0),
        lambda rows, saved: saved.pop(),
        lambda rows, saved: rows.pop(0),
    ],
)
def test_wrong_snapshot_rejected(tmp_path, monkeypatch, mutate):
    with pytest.raises(IntegrityFailure):
        t.replay(campaign(tmp_path, monkeypatch, mutate=mutate))


def test_reject_tamper_and_unknown_rule(tmp_path, monkeypatch):
    root = campaign(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        t.replay(root, rule=RULE | dict(rule_version="2"))
    with pytest.raises(IntegrityFailure):
        t.replay(root, rule=resolve_rule("R001", dict(implementation_commit=COMMIT, ratio_multiplier="6")))
    with pytest.raises(IntegrityFailure):
        t._rules("a" * 40, None)
    obj = next(p for p in (root / "artifact_root").rglob("*") if p.is_file())
    # Simulate an out-of-band swap without making an immutable object writable.
    replacement = root / "replacement"
    replacement.write_bytes(b"x" * obj.stat().st_size)
    replacement.replace(obj)
    with pytest.raises(IntegrityFailure, match="digest differs"):
        t.replay(root)
    monkeypatch.setattr(t.verify, "FEATURE_ID", "a" * 64)
    with pytest.raises(IntegrityFailure, match="Unexpected campaign"):
        t.replay(root)
