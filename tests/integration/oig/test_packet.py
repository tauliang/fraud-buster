import json
import duckdb
import pytest
from fraud_buster.oig import packet, release
from fraud_buster.api.catalog import NotFound
from fraud_buster.cases.service import get_case


@pytest.fixture
def bundle(tmp_path):
    cat = release.baseline()
    ctx = dict(run_id="a" * 64, root=tmp_path, catalog=cat)
    with duckdb.connect() as db:
        (tmp_path / "screen").mkdir()
        for name, query in {
            "leads": """select 'O40' tag,'subject' id,date '2022-04-20' event_date,null::date until_date,false ambiguous""",
            "h": """select * from leads cross join (values
        (1,'2022-10','D0001','both',20,32,15.50,6,true),(2,'2024-01','D0002','billing',12,18,0.0,21,false))
        t(ord,mo,c,role,u,n,amt,lag_m,usable_secondary) cross join (select 'after' period,'selected' flag)""",
            "d": "select 1",
        }.items():
            db.execute(f"create table {name} as {query}")
            db.table(name).write_parquet(str(tmp_path / "screen" / (name + ".parquet")))
        db.execute("drop table h; drop table leads; drop table d")
        for check in packet.CHECKS:
            path = tmp_path / check
            path.mkdir()
            value = dict(
                status="completed",
                items={"O40": {"issues": []}} if check == "administrative" else {},
            )
            (path / "result.json").write_text(json.dumps(value))
        (tmp_path / "screen/result.json").write_text('{"rows":2}')
        results = packet.assemble(ctx, db, tmp_path)
        folder = tmp_path / "packets"
        folder.mkdir()
        (folder / "result.json").write_text(json.dumps(results))
    return ctx, results


def operator():
    return dict(
        sub="worker",
        roles=["administrator", "analyst"],
        data_scopes=packet.grants("test"),
    )


def test_prepare(db, bundle):
    ctx, results = bundle
    item = results["O40"]
    body = item["packet"]
    assert body["views"]["narrow"] == dict(rows=1, lines=32)
    assert body["views"]["all"]["lines"] == 50 and body["zero"] == 1
    assert body["checks"]["dental"]["status"] == "not_applicable"
    assert "subject" not in json.dumps(body)
    op = operator()
    settings = dict(cohort="test", classification="synthetic")
    [first] = packet.publish(db, op, settings, ctx["run_id"], results)
    [again] = packet.publish(db, op, settings, ctx["run_id"], results)
    assert first["action"] == "created" and again["action"] == "reused"
    assert db.execute("select count(*) from oig_packet").fetchone() == (1,)
    assert packet.read(db, op, first["case_id"]) == body
    with pytest.raises(NotFound):
        packet.read(db, op | dict(data_scopes=[]), first["case_id"])
    assert get_case(db, first["case_id"], op)["state"] == "open"


@pytest.mark.parametrize(
    "error,status",
    [
        (TimeoutError, "timed_out"),
        (ValueError, "conflicted"),
        (PermissionError, "denied"),
        (FileNotFoundError, "missing"),
    ],
)
def test_gap(bundle, error, status):
    ctx, _ = bundle

    def bad(db):
        raise error("private")

    with duckdb.connect() as db:
        assert packet.evaluate(bad)(ctx, db, None) == dict(items={}, status=status)
        assert (
            packet.evaluate(lambda db: {"O40": 1})(ctx, db, None)["status"]
            == "completed"
        )


def test_rules():
    assert packet.question(dict(dental=dict(episodes=[dict(doubles=4)])))["rank"] == 1
    assert packet.question(dict(homecare=dict(exclusive_months=3)))["rank"] == 2
    assert packet.question(dict(continuity=dict(transport={"lines": 2})))["rank"] == 3
    assert (
        packet.question(dict(administrative=dict(license_conflict_months=4)))["rank"]
        == 4
    )


def test_worker(db, bundle, monkeypatch):
    ctx, _ = bundle
    settings = dict(
        cohort="test", classification="synthetic", output_root=ctx["root"].parent
    )
    monkeypatch.setattr(release, "run", lambda *a: dict(status="blocked"))
    assert release.watch(db, operator(), settings)["status"] == "blocked"
    monkeypatch.setattr(
        release, "run", lambda *a: dict(status="complete", run_id=ctx["root"].name)
    )
    monkeypatch.setattr(packet, "publish", lambda *a: [{"action": "reused"}])
    assert release.watch(db, operator(), settings)["outcomes"] == {"reused": 1}
    assert (
        release.watch(db, operator() | dict(data_scopes=[]), settings)["status"]
        == "blocked"
    )
