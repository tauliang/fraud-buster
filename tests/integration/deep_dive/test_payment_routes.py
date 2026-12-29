"""The protected payment endpoint rechecks approval, assignment and payer support."""
from fraud_buster.api import payment_routes
from fraud_buster.api.auth import Authenticator
from fraud_buster.deep_dive.registry import Reference
from deep_fixtures.client import auth, publish, receive
from deep_fixtures.paired import paired_reference


def test_only_the_assignee_can_confirm_with_specific_payer_support(dive):
    env = dive
    if not any(getattr(r,"path","").endswith("/{case_id}/payments") for r in env["app"].routes):
        payment_routes.register_payments(env["app"], Authenticator(env["settings"],env["services"]))
    path = "/v1/cases/" + env["id"] + "/payments"
    client = env["client"]
    assert client.get(path).json()["payments"]["status"] == "unavailable"
    raw = paired_reference(env["id"], "discrepancy")
    payload = raw["payload"]["paired_review"]
    ref = Reference.model_validate(raw)
    paired = {k:v for k,v in raw.items() if k not in ("case_id","scope")}
    proof = dict(source_type="audit", question_id="volume", finding_id="payer-check",
                 source_record="private-payer-record", custodian="payer-unit", payer="synthetic-plan",
                 available_at="2026-01-02T00:00:00Z", payload=dict(payer_determinations=[dict(
                     evidence_id=ref.edition().evidence_id, line_ids=[l["line_id"] for l in payload["lines"][1:]],
                     duplicate_line_id=payload["lines"][2]["line_id"])]))
    publish(env, paired)
    receive(env, "audit")
    assert client.get(path, headers=auth(env,"r2")).status_code == 403
    response = client.get(path)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    report = response.json()
    group = report["payments"]["groups"][0]
    command = dict(version=report["version"], group_id=group["id"],
                   decision="confirmed_duplicate", reason="Reviewed payer determination.")
    assert not group["can_confirm"] and client.post(path,json=command).status_code == 409
    publish(env, paired, proof)
    from deep_fixtures.client import read, post
    current = read(env)
    key = next(r["evidence_id"] for r in current["evidence"]["catalog"]
               if r["evidence_id"] != ref.edition().evidence_id)
    post(env,"request",dict(question_id="volume", status="received", evidence_id=key,
                             access_basis="Simulation"))
    assert client.post(path,json=command).status_code == 412
    report = client.get(path).json()
    assert report["payments"]["groups"][0]["can_confirm"]
    command.update(version=report["version"])
    assert client.post(path,json=command | dict(group_id='a'*64)).status_code == 409
    result = client.post(path,json=command)
    assert result.status_code == 200, result.text
    confirmed = result.json()["payments"]
    assert confirmed["confirmed_error_cents"] == 8000 and confirmed["recovered_cents"] is None
    assert confirmed["verified_cents"] == 16000 and confirmed["potential_exposure_cents"] is None
    assert client.get(path).json()["payments"] == confirmed
    assert client.post(path,json=command).status_code == 412
    saved = env["db"].execute("SELECT payload FROM dive_revision ORDER BY version DESC LIMIT 1").fetchone()[0]
    decision = saved["payment_dispositions"][0]
    assert decision["payer_evidence_id"] == key and decision["actor"] == env["actor"]["sub"]
    assert len(decision["roots"]) == 2 and len(decision["transactions"]) == 5
    assert "private-" not in str(decision) and "protected-" not in str(decision)
    publish(env)
    assert client.get(path).status_code == 403
