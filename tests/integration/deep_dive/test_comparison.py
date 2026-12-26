"""Exercise the same durable case, operator preparation and HTTP path as the UI."""

import json

import pytest
from psycopg.types.json import Jsonb

from deep_fixtures.client import read, post, auth
from deep_fixtures.source import seed_episode
from independent_fixture import authority_settings
from fraud_scout.contracts.errors import Forbidden, IntegrityFailure
from fraud_scout.deep_dive import comparison
from fraud_scout.deep_dive.source import SCOPE


@pytest.fixture
def paired(api_env, tmp_path):
    e = api_env
    s = e["app"].state.settings
    s.update(authority_settings(s, tmp_path / "authority.json"))
    s.update(provider_source_roots=[tmp_path], deep_dive_file=tmp_path / "audit.json")
    e["actor"] = dict(sub="fictional-analyst", roles=["analyst"], data_scopes=[SCOPE])
    e["client"].headers.update(auth(e, "fictional-analyst", "analyst"))
    case = seed_episode(e["db"], e["actor"], s, related=True)
    e["bundle"] = case["provider_refs"][0]["bundle"]
    e["id"] = case["case_id"]
    e["path"] = f"/v1/cases/{e['id']}/deep-dive"
    return e


def link_input(e):
    result = read(e)["related"]
    return {"digest": result["digest"], "episode": result["pairs"][0]["episode"]}


def test_autodiscovery_permissions_relink_and_trace(paired):
    e = paired
    db = e["db"]
    settings = e["app"].state.settings
    d = read(e)
    (pair,) = d["related"]["pairs"]
    assert [s["code"] for s in pair["series"]] == ["97530", "97110"]
    assert pair["comparison"]["peers"]["suppressed"]
    assert "row_group" not in json.dumps(d)
    assert d["related"]["provider"]["status"] == "unavailable"
    params = link_input(e)
    args = db, e["id"], e["actor"], params["episode"], "97110"
    with pytest.raises(Forbidden):
        comparison.coordinates(*args, "2022-12", settings)
    assert comparison.publish(db, e["actor"], settings, e["bundle"]) == params["digest"]
    assert db.execute("select count(*) from dive_comparison").fetchone()[0] == 1
    post(e, "link_pair", params | dict(episode="injected"), status=412)
    post(e, "link_pair", params | dict(digest="stale"), status=412)
    update = post(e, "link_pair", params)
    assert update["version"] == d["version"] + 1
    assert update["related"]["linked"] == params["episode"]
    assert post(e, "link_pair", params)["version"] == update["version"]
    assert (
        db.execute(
            "select count(*) from dive_revision where action='link_pair'"
        ).fetchone()[0]
        == 1
    )
    stale = dict(action="link_pair", version=d["version"], parameters=params)
    assert e["client"].post(e["path"], json=stale).status_code == 412
    assert e["client"].get(e["path"], headers=auth(e, "r1")).status_code == 403
    assert (
        e["client"]
        .get(e["path"], headers={"Authorization": "Bearer " + e["token"]()})
        .status_code
        == 403
    )
    assert len(comparison.coordinates(*args, "2022-12", settings)) == 2
    with pytest.raises(ValueError):
        comparison.coordinates(*args, "2024-01", settings)
    with pytest.raises(IntegrityFailure):
        comparison.publish(
            db, e["actor"], settings, e["bundle"] | {"bundle_id": "a" * 64}
        )


def test_dated_correction_requires_deliberate_refresh(paired):
    e = paired
    db = e["db"]
    post(e, "link_pair", link_input(e))
    post(
        e,
        "recommend",
        dict(
            question_id="both",
            action="seek_records",
            owner="Analyst",
            rationale="Awaiting records",
        ),
    )
    key, payload = db.execute(
        "select bundle_id,payload from dive_comparison"
    ).fetchone()
    payload["history_id"] = "b" * 64
    digest = comparison._digest(payload)
    db.execute(
        "INSERT INTO dive_comparison(bundle_id,digest,payload) VALUES(%s,%s,%s)",
        (key, digest, Jsonb(payload)),
    )
    assert read(e)["related"]["superseded"]
    post(e, "refresh_pair", {"latest": "old"}, status=412)
    post(e, "export", {}, status=412)
    d = post(e, "refresh_pair", {"latest": digest})
    assert not d["related"]["linked"] and d["related"]["digest"] == digest
    assert not d["reports"]["recommendation"]
    assert db.execute("select count(*) from dive_comparison").fetchone()[0] == 2
    db.execute(
        "INSERT INTO dive_comparison(bundle_id,digest,payload) VALUES(%s,%s,%s)",
        (key, "f" * 64, Jsonb(payload)),
    )
    assert e["client"].get(e["path"]).status_code >= 400


def test_original_case_is_still_standalone(dive):
    assert read(dive)["related"] is None
    post(dive, "link_pair", dict(digest="a" * 64, episode="b" * 64), status=412)
