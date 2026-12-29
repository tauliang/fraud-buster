"""Exercise the same durable case, operator preparation and HTTP path as the UI."""

import json

import pytest
from psycopg.types.json import Jsonb

from deep_fixtures.client import read, post, auth
from deep_fixtures.source import seed_episode
from independent_fixture import authority_settings
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.deep_dive import comparison
from fraud_buster.deep_dive.source import SCOPE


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


def _save(e):
    post(
        e,
        "recommend",
        dict(
            question_id="both",
            action="seek_records",
            owner="Analyst",
            rationale="Restricted internal rationale",
        ),
    )
    d = post(e, "export", {})
    url = e["path"] + "/exports/" + d["reports"]["exports"][0]["digest"]
    return d, url


def test_unsent_draft_preserves_history_and_denies_former_assignee(paired):
    e = paired
    post(e, "link_pair", link_input(e))
    post(
        e, "request", dict(question_id="volume", status="draft", due_date="2027-01-02")
    )
    d, url = _save(e)
    get = e["client"].get
    summary = get(url + "/summary").json()["artifact"]
    assert d["reports"]["exports"][0]["summary"] == summary
    brief = get(url + "/record").json()["artifact"]["paired"]
    assert brief["network"]["unusable"] == 5315 and brief["network"]["lines"] == 5363
    assert (
        brief["request"]["delivery"] == "Unsent draft"
        and brief["request"]["state"] is None
    )
    assert "2027-01-02" in str(brief["request"])
    assert brief["recoveries"] == ["2023-08"]
    assert brief["review"]["status"] == "unavailable"
    assert summary["paired"]["eligible"] is None
    assert summary["paired"]["results"][1]["missing"] == 2876
    for private in [
        "fictional-analyst",
        "Analyst",
        "rationale",
        "source_digest",
        "evidence_id",
        "custodian_id",
        "row_group",
        e["id"],
        e["bundle"]["bundle_id"],
        "private-",
    ]:
        assert private not in json.dumps(summary)
    change = dict(
        command_id="move",
        type="assign",
        expected_version=d["version"],
        reason="Change owner",
        parameters={"assignee": "r2"},
    )
    assert (
        e["client"]
        .post(e["path"].replace("deep-dive", "events"), json=change)
        .status_code
        == 200
    )
    for kind in ["/record", "/summary"]:
        assert get(url + kind).status_code == 403
        assert get(url + kind, headers=auth(e, "r2")).status_code == 200


def test_correction_cannot_rewrite_a_saved_brief(paired):
    from deep_fixtures.client import receive
    from deep_fixtures.paired import paired_reference
    from fraud_buster.deep_dive.reports import redact

    e = paired
    post(e, "link_pair", link_input(e))
    path = e["app"].state.settings["deep_dive_file"]
    first = paired_reference(e["id"])
    correction = paired_reference(e["id"], "discrepancy")
    correction.update(
        version="v2", supersedes="v1", available_at="2026-02-02T00:00:00Z"
    )
    correction["payload"]["paired_review"]["source_version"] = "v2"
    path.write_text(json.dumps(dict(contract_version=1, records=[first, correction])))
    before = receive(e, "audit")["related"]["brief"]
    assert before["review"]["codes"][0]["restored_ids"] == 2439
    assert "private-" not in str(before)
    _, url = _save(e)
    after = receive(e, "audit", "v2")
    assert after["reports"]["recommendation"] is None
    post(e, "export", {}, status=400)
    second = after["related"]["brief"]
    assert second["review"]["codes"][1]["volume"] == "review_discrepancy"
    assert not second["review"]["versions"][0]["current"]
    saved, updated = _save(e)
    assert url != updated and len(saved["reports"]["exports"]) == 2
    get = e["client"].get
    old = get(url + "/record").json()["artifact"]
    assert old["paired"] == before
    old["paired"]["series"][0]["code"] = "Private"
    with pytest.raises(IntegrityFailure):
        redact(old)
    digest = "f" * 64
    e["db"].execute(
        """INSERT INTO dive_export(case_id,version,created_at,digest,record,summary)
           SELECT case_id,version+1000,created_at,%s,record,summary
           FROM dive_export WHERE digest=%s""",
        (digest, url.split("/")[-1]),
    )
    assert get(e["path"] + "/exports/" + digest + "/summary").status_code >= 400


def test_blind_vote_hides_link_and_draft(paired):
    from deep_fixtures.sampled import sampled
    from deep_fixtures.votes import start, opinion

    e = paired
    post(e, "link_pair", link_input(e))
    sampled(e)
    row = start(e)
    blind = post(e, "review_vote", opinion(row), headers=auth(e, "r2"))
    assert blind["restricted"] and "related" not in blind
    _, url = _save(e)
    assert e["client"].get(url + "/record", headers=auth(e, "r2")).status_code == 403
    assert "Checked against payer" not in e["client"].get(url + "/record").text
