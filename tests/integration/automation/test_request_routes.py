"""Real case edits remain internal drafts and cannot be repeated from stale snapshots."""
from fraud_buster.api import request_routes
from fraud_buster.api.auth import Authenticator
from fraud_buster.automation import requests, hypotheses, packet
from fraud_buster.cases.service import get_case
from tests.integration.cases.test_commands import reviewing, actor


def test_draft_endpoint_saves_only_the_current_scoped_server_projection(api_env, monkeypatch):
    env = api_env
    if not any("automation/requests" in getattr(r, "path", "") for r in env["app"].routes):
        request_routes.register_requests(env["app"], Authenticator(env["settings"], env["services"]))
    record = reviewing(env)
    ctx = dict(as_of="2026-10-20", actor=actor(env), case=record, custodians={
        "identifiers":dict(custodian="public-unit", access_basis="internal")})
    proof = packet.build(record, ctx)
    drafts = requests.prepare(proof, hypotheses.evaluate(proof), ctx)
    snapshot = dict(version=record["version"], requests=drafts)
    monkeypatch.setattr(request_routes, "_latest", lambda *a:snapshot)
    path = "/v1/cases/" + record["case_id"] + "/automation/requests"
    post = lambda i, **kw: env["client"].post(path, json=dict(request_id=drafts[i]["request_id"]), **kw)
    assert post(0, headers={"Authorization":"Bearer "+env["token"](sub="unauthorized")}).status_code == 403
    assert post(1).status_code == 409
    result = post(0)
    assert result.status_code == 200 and result.json()["status"] == "draft"
    assert post(0).status_code == 412
    saved = get_case(env["db"], record["case_id"], actor(env))["evidence_requests"]
    assert len(saved) == 1 and saved[0]["status"] == "draft" and saved[0]["response_ids"] == []
