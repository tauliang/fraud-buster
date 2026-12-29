"""The story fixtures are invented and intentionally cross a year boundary."""

import hashlib
import json
from dataclasses import replace

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi import FastAPI, APIRouter
from fastapi.testclient import TestClient

from fraud_buster.api.auth import principal
from fraud_buster.contracts.errors import CapabilityBlocked, Forbidden, IntegrityFailure
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.playbook import comparison as c, compare_routes as routes
from fraud_buster.playbook.thresholds import Replay, Run


def run(i, months, code="T1234"):
    return Run(
        f"{1000000000 + i}",
        code,
        tuple(months),
        tuple(f"private-{i}-{code}-{m}" for m in months),
    )


@pytest.fixture
def source():
    months = ["2021-11", "2021-12", "2022-01", "2022-02", "2022-03"]
    base = [run(i, months) for i in range(22)] + [run(0, months, "T1235")]
    alt = [run(i, months) for i in range(11)] + [run(11, months[1:])]
    alt.extend(run(12, [m]) for m in months[::2])
    return Replay(
        "a" * 64,
        {k: str(k) * 64 for k in c.CUTOFFS},
        {4: tuple(base), 6: tuple(alt)},
        dict(
            start_month="2020-01",
            end_month="2023-12",
            release_date="2025-01-01",
            as_of="2025-05-30",
            preliminary_windows_excluded=9,
        ),
    )


def test_reconcile_and_inspect(source):
    changes = c.compare(source, 6, {})
    aggregate = c.report(source, 6, changes)["report"]
    assert (aggregate["lost"], aggregate["retained"], aggregate["shortened"]) == (
        10,
        12,
        1,
    )
    assert (aggregate["split"], aggregate["split_parts"]) == (1, 3)
    assert aggregate["billers"] == dict(baseline=22, candidate=13, delta=-9)
    assert aggregate["episodes"] == dict(baseline=23, candidate=15, delta=-8)
    assert aggregate["windows"] == dict(baseline=115, candidate=62, delta=-53)
    assert "private-" not in json.dumps(aggregate) and "1000000000" not in json.dumps(
        aggregate
    )
    first = c.report(source, 6, changes, page=1)
    assert first["more"] and first["items"][13]["surviving"] == []
    row = first["items"][12]
    assert row["coverage"] == "unknown" and row["surviving"] == [
        [r] for r in row["original"][::2]
    ]
    assert len(c.report(source, 6, changes, page=2)["items"]) == 3
    groups = {
        (r.billing_npi, r.hcpcs, r.months[0]): ("mixed", False) for r in source.runs[4]
    }
    filtered = c.report(
        source,
        6,
        c.compare(source, 6, groups),
        code="T1234",
        coverage="mixed",
        start="2021-11",
        end="2021-11",
        category="retained",
    )["report"]
    assert filtered["shortened"] == 1 and filtered["windows"]["candidate"] == 59
    for kwargs in [
        dict(category="split"),
        dict(page=1, category="split"),
        dict(start="2021-12"),
        dict(coverage="unknown", code="T1235"),
    ]:
        with pytest.raises(Forbidden):
            c.report(source, 6, changes, **kwargs)
    for kwargs in [
        dict(page=0),
        dict(category="other"),
        dict(start="2020-13"),
        dict(code="%"),
        dict(end="2020-00"),
    ]:
        with pytest.raises(ValueError):
            c.report(source, 6, changes, **kwargs)


def test_parquet_history_and_rates(source, tmp_path):
    rows = []
    for r in source.runs[4]:
        for i in range(-8, 5):
            m = month_name(month_index(r.months[0]) + i)
            from datetime import date

            rows.append(
                dict(
                    billing_npi=r.billing_npi,
                    hcpcs=r.hcpcs,
                    service_month=m,
                    period=date.fromisoformat(m + "-01"),
                    known_role_fraction=int(i < -2),
                    original_cells=1,
                    counterparty_concentration=1,
                    eligibility="evaluable",
                    period_status="primary_2018_2023",
                )
            )
    path = tmp_path / "fake.parquet"
    pq.write_table(pa.Table.from_pylist(rows), path)
    checksum = hashlib.sha256(hashlib.sha256(path.read_bytes()).digest()).hexdigest()
    source = replace(
        source,
        summary=source.summary | dict(feature_hash=checksum),
        feature_paths=(str(path),),
    )
    assert {x.coverage for x in c.compare(source, 6)} == {"loss_at_onset"}
    r = c.rate(source, 6, "T1234", "2021-11", "2022-03")
    assert r.eligible == 110 and r.flags == 62 and r.version == source.versions[6]
    with pytest.raises(Forbidden):
        c.rate(source, 6, "T1235", "2021-11", "2022-03")
    pq.write_table(pa.Table.from_pylist(rows[:-1]), path)
    with pytest.raises(IntegrityFailure):
        c.rate(source, 6, "T1234", "2021-11", "2022-03")
    with pytest.raises(IntegrityFailure):
        c.histories(source)


def test_broken_groups_fail_closed(source):
    a = source.runs[4][0]
    with pytest.raises(ValueError):
        c.compare(source, 4, {})
    for alt in [
        (a, a),
        (run(1, ["2021-11", "2022-02"]),),
        (run(34, a.months),),
        (run(0, a.months[:2]), run(0, a.months[2:])),
        (replace(a, observation_ids=()),),
    ]:
        with pytest.raises(IntegrityFailure):
            c.compare(replace(source, runs={4: source.runs[4], 6: alt}), 6, {})


def test_api_requires_scope_on_each_request(source, monkeypatch):
    app = FastAPI()
    app.state.services = {}
    scopes = [c.SCOPE]

    def register():
        api = APIRouter()
        routes.register_comparison(
            api,
            app,
            lambda _: principal(dict(sub="a", roles=["reviewer"], data_scopes=scopes)),
            lambda _, body: body,
        )
        app.include_router(api)
        return TestClient(app)

    path = "/threshold-comparison?cutoff=6"
    monkeypatch.delenv("FRAUD_BUSTER_THRESHOLD_ROOT", raising=False)
    with pytest.raises(CapabilityBlocked):
        register().get(path)
    app = FastAPI()
    app.state.services = {}
    monkeypatch.setenv("FRAUD_BUSTER_THRESHOLD_ROOT", "operator")
    calls = []

    def loader(root):
        calls.append(str(root))
        return source, {6: c.compare(source, 6, {})}

    monkeypatch.setattr(routes, "load_reports", loader)
    client = register()
    with pytest.raises(ValueError):
        client.get("/threshold-comparison?cutoff=4")
    resp = client.get(path)
    assert resp.status_code == 200 and "no-store" in resp.headers["cache-control"]
    assert resp.json()["report"]["split"] == 1
    assert client.get(path + "&page=1").json()["more"] and calls == ["operator"]
    scopes.append(c.SCOPE | dict(cohort="independent-threshold-review"))
    with pytest.raises(Forbidden):
        client.get(path + "&page=1")
    scopes.clear()
    for suffix in ("", "&page=1"):
        with pytest.raises(Forbidden):
            client.get(path + suffix)
