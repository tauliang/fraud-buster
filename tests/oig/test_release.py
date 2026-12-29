from concurrent.futures import ThreadPoolExecutor
import json
import shutil

import pytest
import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.oig import release as r


@pytest.fixture
def settings(tmp_path):
    raw = tmp_path / "relocated"
    raw.mkdir()
    ref = tmp_path / "ref"
    ref.mkdir()
    catalog = r.baseline()
    for key, entry in catalog["sources"].items():
        if key == "oig":
            path = ref / entry["name"]
            path.write_text("NPI,EXCLDATE\n,20230202\n")
            entry["schema"] = ["NPI", "EXCLDATE"]
        else:
            path = raw / entry["name"]
            pq.write_table(pa.table({"x": [1]}), path)
            entry["schema"] = {"x": "int64"}
        entry.update(rows=1, bytes=path.stat().st_size, sha256=r.digest(path))
    return dict(
        raw_root=raw,
        reference_root=ref,
        output_root=tmp_path / "private",
        catalog=catalog,
    )


def test_run_relocated_and_recovery(settings):
    calls = []

    def first(ctx, db, work):
        assert db.sql("select count(*) from editions").fetchone() == (5,)
        assert db.sql("select ref_ord from oig").fetchall() == [(0,)]
        (work / "output").write_text("ok")
        calls.append(1)
        return {"count": 1}

    def second(ctx, db, work):
        if len(calls) == 1:
            calls.append(2)
            raise RuntimeError("sensitive")
        return {}

    plan = {"one": first, "two": second}
    res = r.run(settings, plan)
    assert res["status"] == "retry" and "sensitive" not in str(res)
    path = settings["output_root"] / res["run_id"]
    assert not (path / "complete.json").exists()
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(lambda _: r.run(settings, plan), range(2))
    assert a["status"] == b["status"] == "complete"
    assert a["run_id"] == b["run_id"] and len(calls) == 2
    (path / "one" / "output").write_text("corrupt")
    assert r.run(settings, plan)["reason"] == "checkpoint_integrity"
    shutil.rmtree(path)
    assert r.run(settings, plan)["status"] == "complete"
    assert (
        json.loads((path / "complete.json").read_text())["catalog"]["preliminary_from"]
        == "2024-01-01"
    )
    assert r.run(settings | dict(cancelled=lambda: True), plan)["reason"] == "cancelled"


@pytest.mark.parametrize(
    "change,reason",
    [
        (dict(name="../x"), "unsafe_source"),
        (dict(name="absent"), "missing"),
        (dict(sha256="a" * 64), "digest"),
        (dict(rows=2), "rows"),
        (dict(bytes=0), "size"),
        (dict(schema=["other"]), "schema"),
        (dict(known_at="2099-01-01"), "unavailable"),
    ],
)
def test_fail_closed(settings, change, reason):
    settings["catalog"]["sources"]["oig"].update(change)
    result = r.run(settings, {})
    assert result == dict(status="blocked", stage="oig", reason=reason)


def test_budget_and_catalog(settings):
    assert r.run(settings | dict(threads=100), {})["reason"] == "budget"
    assert (
        r.run(settings | dict(output_root=settings["raw_root"] / "out"), {})["reason"]
        == "unsafe_output"
    )
    assert r.run(settings | dict(seconds=0.000001), {})["reason"] == "timeout"
    src = settings["catalog"]["sources"]["hcpcs"]
    old = r.run(settings, {})["run_id"]
    path = settings["raw_root"] / src["name"]
    pq.write_table(pa.table({"x": [2]}), path)
    assert r.run(settings, {})["status"] == "blocked"
    src.update(sha256=r.digest(path), bytes=path.stat().st_size)
    assert r.run(settings, {})["run_id"] != old
    src["schema"] = {}
    assert r.run(settings, {})["reason"] == "schema"
    del settings["catalog"]["sources"]["oig"]
    assert r.run(settings, {})["reason"] == "catalog"


def test_worker(settings):
    from fraud_buster.automation.worker import tick

    assert (
        tick(None, {}, settings | dict(mode="oig", verify_only=True))["reason"]
        == "denied"
    )
    assert (
        tick(
            None,
            dict(roles=["administrator"]),
            settings | dict(mode="oig", verify_only=True),
        )["status"]
        == "complete"
    )
