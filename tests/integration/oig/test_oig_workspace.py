import json
from fraud_buster.oig import packet, release, requests
from test_origin import client
from test_packet import operator, bundle  # noqa: F401


def test_workspace(db, bundle):
    ctx, items = bundle
    p = items["O40"]
    body = p["packet"]
    plan = requests.draft(
        "O40", [dict(month="2024-01", sha256="a" * 64, ordinal=111)], ["Trace"]
    )
    body["evidence"]["requests"] = dict(
        selected=1,
        draft=plan,
        locators=[dict(ordinal=111, code="D0001", month="2024-01", reasons=["test"])],
    )
    p["episode"]["evidence_refs"] = [release.identity(body)]
    who = operator()
    [outcome] = packet.publish(
        db, who, dict(cohort="test", classification="synthetic"), ctx["run_id"], items
    )
    cid = outcome["case_id"]
    path = "/v1/oig/" + cid
    with client(db, who) as api:
        assert api.post("/v1/oig/replay").status_code == 404
        api.app.state.settings.update(
            oig_local_demo=True,
            oig_redeliver=lambda conn, actor: dict(outcomes=dict(reused=1)),
            oig_routes={"unit": dict(custodian="secret")},
        )
        assert api.post("/v1/oig/replay").json()["reused"] == 1
        queue = api.get("/v1/oig").json()
        assert queue["items"][0]["tag"] == "O40" and queue["can_replay"]
        result = api.get(path).json()
        assert result["case_id"] == cid and not result["assigned"]
        assert "ordinal" not in json.dumps(result)
        assert (
            api.post(
                path + "/draft", json=dict(expected_version=1, route="unit")
            ).status_code
            == 403
        )
        assert (
            api.post(path + "/claim", json=dict(expected_version=1)).status_code == 200
        )
        assert (
            api.post(
                path + "/draft", json=dict(expected_version=1, route="unit")
            ).status_code
            == 412
        )
        assert (
            api.post(
                path + "/draft", json=dict(expected_version=2, route="unit")
            ).status_code
            == 200
        )
        assert api.get(path).json()["assigned"]
        assert "secret" not in api.get(path).text
        assert api.post(path + "/receive", json={}).status_code == 400
        export = api.get(path + "/summary")
        assert export.json()["version"] == 3 and "ordinal" not in export.text
        assert (
            "secret" not in export.text
            and "attachment" in export.headers["content-disposition"]
        )
    with client(db, who | dict(data_scopes=[])) as api:
        assert api.get("/v1/oig").json()["items"] == []
        assert (
            api.get(path).status_code == api.get(path + "/summary").status_code == 404
        )
