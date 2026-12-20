import json
from deep_fixtures.client import auth, read, post, publish, receive


def test_receipts_are_private_idempotent_and_not_conclusions(dive):
    path, client = dive["path"], dive["client"]
    publish(dive, dict(source_type="audit", payload={"private": "sensitive-canary"}),
            dict(source_type="audit", version="v2", supersedes="v1", payload={"update": 1}))
    assert client.get(path, headers=auth(dive, "alias")).status_code == 403
    assert client.get(path, headers=auth(dive, "r2")).status_code == 403
    assert "sensitive-canary" not in client.get(path).text
    post(dive, "request", dict(question_id="volume", status="received", access_basis="approved",
                               evidence_id="a"*64), status=403)
    d = receive(dive, "audit")
    assert d["investigation"]["questions"]["volume"]["status"] == "open"
    assert receive(dive, "audit")["version"] == d["version"]
    key = d["choices"]["volume"][0]["value"]
    post(dive, "question", dict(question_id="volume", owner="r1", status="explained", citation=key,
                               hypothesis="Changed billing units", contrary="", rationale="Checked dates"))
    d = receive(dive, "audit", "v2")
    assert d["investigation"]["questions"]["volume"]["status"] == "contested"
    assert len(d["evidence"]["requests"][1]["history"]) == 2
    assert "sensitive-canary" not in json.dumps(d)
    assert "sensitive-canary" not in str(dive["db"].execute("SELECT payload FROM dive_revision").fetchall())
    assert dive["db"].execute("SELECT count(*) FROM dive_access").fetchone()[0] >= 5
    publish(dive)
    assert client.get(path).status_code == 403


def test_blocked_unsent_requests(dive):
    assert not read(dive)["evidence"]["catalog"]
    post(dive, "request", dict(question_id="volume", status="requested"), status=400)
    for q in ("identifiers","volume"):
        post(dive,"request",dict(question_id=q, status="draft", due_date="2026-12-23"))
    d = post(dive,"request",dict(question_id="volume",status="blocked",reason="No agreement",
                               next_step="Find custodian"))
    assert d["evidence"]["requests"][1]["status"] == "blocked"
    assert not d["choices"]["volume"]
    assert d["investigation"]["approved_on"] is None
