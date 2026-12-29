"""Exercise a miniature, test-pinned archive and an isolated native case database."""

import hashlib
import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from deep_fixtures.source import write_source, identifier
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.deep_dive import source
from fraud_buster.investigations.contracts import make_manifest
from fraud_buster.playbook import verify
from fraud_buster.storage.artifacts import commit_artifact
from fraud_buster.storage.mounts import artifact_path


@pytest.fixture
def campaign(tmp_path, monkeypatch):
    raw = tmp_path / "raw"
    archive = tmp_path / "archive"
    build = archive / "build_root"
    store = archive / "artifact_root"
    cases = tmp_path / "cases"
    for directory in (raw, build, store, cases):
        directory.mkdir(parents=True)
    publisher, counts = write_source(raw)
    entry = dict(
        key="hcpcs",
        filename="medicaid-provider-spending.parquet",
        sha256=publisher["sha256"],
        bytes=publisher["bytes"],
        rows=12,
    )
    cfg = dict(
        as_of="2026-10-20",
        transform_commit="c" * 40,
        dependency_lock_hash="a" * 64,
        sources=[entry],
        references=[dict(kind="family", filename="test.json", sha256="f" * 64, known_at="2026-01-01")],
    )
    protocol = make_manifest("protocol", cfg, dict(config=cfg))

    def commit(name, rows):
        path = tmp_path / name
        pq.write_table(pa.Table.from_pylist(rows), path)
        return commit_artifact(path, store, hashlib.sha256(path.read_bytes()).hexdigest())

    months = [
        dict(
            billing_npi=identifier(0),
            hcpcs="97530",
            service_month=month,
            period_status="primary_2018_2023",
            released_lines=count,
            known_role_fraction=int(i < 6),
        )
        for i, (month, count) in enumerate(counts.items())
    ]
    flag = months[-1] | dict(
        hypothesis="persistent_growth",
        eligibility="evaluable",
        minimum_scoring_lines=569,
        baseline_twice=157,
        original_cells=1,
        counterparty_concentration=1,
    )
    candidate = commit(
        "flags", [flag, flag | dict(period_status="preliminary_2024", service_month="2024-02")]
    )
    features = make_manifest(
        "features",
        protocol,
        dict(
            feature_partitions=[commit("months", months)],
            rule_candidates=[candidate],
            edge_partitions=[],
        ),
    )
    for item in [protocol, features]:
        path = build / f"{item['stage']}-{protocol['manifest_id']}.json"
        path.write_text(json.dumps(item))
    monkeypatch.setattr(verify, "PROTOCOL", protocol["manifest_id"])
    monkeypatch.setattr(verify, "FEATURE_ID", features["manifest_id"])
    monkeypatch.setattr(verify, "PARTITIONS", 1)
    monkeypatch.setattr(
        verify,
        "EXPECTED",
        dict(
            growth=dict(windows=1, episodes=1, billers=1, ambiguous=1),
            preliminary_windows=1,
        ),
    )
    actor = dict(sub="operator", roles=["analyst"], data_scopes=[source.SCOPE])
    settings = dict(artifact_root=cases, provider_source_roots=[raw])
    return dict(
        raw=raw,
        archive=archive,
        digest=publisher["sha256"],
        actor=actor,
        settings=settings,
        args=[actor, settings, archive, raw],
        candidate=candidate,
    )


def test_publisher_pin_cannot_be_satisfied_by_a_lookalike(campaign, monkeypatch, capsys):
    c = campaign
    cli = ["--root", str(c["archive"]), "--raw-root", str(c["raw"])]
    with pytest.raises(SystemExit) as stop:
        source.main(cli)
    assert stop.value.code == 1
    assert "February 9" in capsys.readouterr().err
    monkeypatch.setattr(source, "PUBLISHER", c["digest"])
    source.main(cli)
    output = capsys.readouterr().out
    assert all(word not in output for word in (identifier(0), "row_group", "ordinal", "npi", "file://"))
    data = json.loads(output)
    assert data["release"] == "2026-02-09"
    assert data["first_window_end"] == "2023-02" and data["first_affected_month"] == "2022-12"
    assert data["before"] == dict(released_lines=511, identified_lines=511)
    assert data["after"] == dict(released_lines=2439, identified_lines=0)
    assert [m["released_lines"] for m in data["months"]] == [74, 83, 109, 50, 48, 147, 569, 1065, 805]
    assert sum(m["source_cells"] for m in data["months"]) == 12
    assert data["months"][6]["over_prior_month"] == 569 / 147
    assert data["months"][8]["over_prior_month"] == 805 / 1065
    assert data["baseline_median"] == 78.5 and data["strict_cutoff"] == 314
    assert data["scoring_mean"] == 813 and round(data["mean_over_baseline"], 2) == 10.36


def test_fail_closed_on_missing_input_wrong_manifest_or_modified_partition(campaign, monkeypatch):
    c = campaign
    monkeypatch.setattr(source, "PUBLISHER", c["digest"])
    with pytest.raises(IntegrityFailure, match="missing or invalid"):
        source.replay(c["archive"] / "missing", c["raw"])
    with monkeypatch.context() as m:
        m.setattr(verify, "FEATURE_ID", "b" * 64)
        with pytest.raises(IntegrityFailure, match="Unexpected archived"):
            source.replay(c["archive"], c["raw"])
    with monkeypatch.context() as m:
        m.setitem(verify.EXPECTED, "preliminary_windows", 0)
        with pytest.raises(IntegrityFailure, match="preliminary"):
            source.replay(c["archive"], c["raw"])
    part = artifact_path(c["candidate"])
    part.chmod(0o600)
    part.write_bytes(b"X" + part.read_bytes()[1:])
    with pytest.raises(IntegrityFailure, match="digest differs"):
        source.replay(c["archive"], c["raw"])


def test_operator_only_replay_preserves_assignment_audit_and_source(db, campaign, monkeypatch):
    c = campaign
    monkeypatch.setattr(source, "PUBLISHER", c["digest"])
    actor, settings, archive, raw = c["args"]
    for person in [actor | dict(data_scopes=[]), actor | dict(roles=["administrator"])]:
        with pytest.raises(Forbidden):
            source.open_episode(db, person, settings, archive, raw)
    with pytest.raises(Forbidden):
        source.open_episode(db, actor, settings, archive, raw.parent)
    assert db.execute("SELECT count(*) FROM provider_dossier").fetchone()[0] == 0
    case = source.open_episode(db, *c["args"])
    assert not case["assignee"] and case["state"] == "open"
    current = apply_command(
        db,
        case["case_id"],
        actor,
        dict(
            command_id="own",
            type="claim",
            expected_version=1,
            reason="Review the source",
        ),
    )
    assert current["version"] == 2
    assert source.open_episode(db, *c["args"]) == current
    assert source.open_episode(db, actor | dict(sub="second"), settings, archive, raw) == current
    assert db.execute("SELECT count(*) FROM review_case").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM review_event").fetchone()[0] == 2
    path = raw / "medicaid-provider-spending.parquet"
    content = path.read_bytes()
    # Change original row bytes with no change in length.
    changed = content.replace(identifier(0).encode(), identifier(1).encode())
    assert len(changed) == len(content) and changed != content
    path.write_bytes(changed)
    with pytest.raises(IntegrityFailure, match="digest differs"):
        source.open_episode(db, *c["args"])
    assert get_case(db, current["case_id"], actor) == current


def test_generic_provider_route_reopens_episode_and_checks_scope(dive):
    db, actor, client = dive["db"], dive["actor"], dive["client"]
    case = get_case(db, dive["id"], actor)
    bundle = case["provider_refs"][0]["bundle"]
    assert source.exhibit(bundle)["classification"] == "synthetic"
    with pytest.raises(IntegrityFailure):
        source.exhibit(bundle | dict(rows=1))
    body = dict(dossier_id=bundle["dossier_id"], title="Second review")
    headers = {
        "Idempotency-Key": "another-operator",
        "Authorization": "Bearer "
        + dive["token"](
            sub="second",
            data_scopes=[source.SCOPE],
        ),
    }
    opened = client.post("/v1/provider-cases", json=body, headers=headers)
    assert opened.status_code == 201 and opened.json()["case_id"] == case["case_id"]
    assert db.execute("SELECT count(*) FROM review_case").fetchone()[0] == 1
    route = "/v1/provider-dossiers/" + bundle["dossier_id"]
    cells = client.get(route).json()["source_cells"]
    assert len(cells) == 12
    for month in source.exhibit(bundle)["months"]:
        selected = [r for r in cells if r["service_month"] == month["month"]]
        assert sum(r["released_lines"] for r in selected) == month["released_lines"]
        assert all(r["source_revision_id"] == bundle["source"]["revision_id"] for r in selected)
    headers["Authorization"] = "Bearer " + dive["token"](data_scopes=[])
    assert client.get(route, headers=headers).status_code == 403
    assert client.post("/v1/provider-cases", json=body, headers=headers).status_code == 403


def test_new_source_pin_requires_review_and_cannot_replace_a_registered_episode(
    dive, tmp_path, monkeypatch
):
    from deep_fixtures.source import seed_episode

    db, actor = dive["db"], dive["actor"]
    settings = dive["settings"]
    existing = get_case(db, dive["id"], actor)
    bundle = existing["provider_refs"][0]["bundle"]
    with monkeypatch.context() as m:
        m.setattr(source, "PUBLISHER", bundle["source"]["sha256"])
        with pytest.raises(IntegrityFailure, match="classification"):
            source.exhibit(bundle)
    with monkeypatch.context() as m:
        m.setattr(source, "COUNTS", [0] * 9)
        with pytest.raises(IntegrityFailure, match="Original rows"):
            source.exhibit(bundle)
    other = tmp_path / "different-source-root"
    other.mkdir()
    # A newly registered dossier with the same counts but a different source pin
    # must stop even if a different actor and idempotency key initiate creation.
    with pytest.raises(IntegrityFailure, match="Episode pin differs"):
        seed_episode(db, actor | dict(sub="other"), settings | dict(provider_source_roots=[other]))
    assert get_case(db, dive["id"], actor) == existing
    assert db.execute("SELECT count(*) FROM review_case").fetchone()[0] == 1
