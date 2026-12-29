"""Four isolated synthetic investigations. Only allowlisted aggregates leave the test."""
from datetime import UTC, datetime, timedelta
import json
import os
from pathlib import Path

import pytest

from deep_fixtures.client import auth, post, publish, read, receive
from deep_fixtures.paired import paired_reference
from deep_fixtures.payments import claims, event
from deep_fixtures.sampled import LINE, sampled
from deep_fixtures.votes import agree, opinion, start
from fraud_buster.automation import deadlines, inputs, preparation, reassessment
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden
from tests.integration.deep_dive.test_comparison import link_input, paired  # noqa: F401


@pytest.fixture(scope="module")
def receipt():
    cases, results = set(), {}

    def add(env, name, values):
        assert env["id"] not in cases
        cases.add(env["id"])
        case = get_case(env["db"], env["id"], env["actor"])
        assert case["state"] == "open" and case["disposition"] is None and not case["readiness"]
        assert case["assignee"] == env["actor"]["sub"]
        evidence = read(env)
        assert all(r["status"] != "requested" for r in evidence["evidence"]["requests"])
        assert evidence["source"]["classification"] == "synthetic"
        results[name] = dict(assigned=True, status=case["state"], disposition=case["disposition"],
                             requests_sent=0, **values)

    yield add
    if len(results) == 4 and (path := os.getenv("FRAUD_BUSTER_SYNTHETIC_RECEIPT")):
        output = json.dumps(dict(classification="synthetic", **results), indent=2, sort_keys=True)
        assert all(case_id not in output for case_id in cases)
        assert all(marker not in output for marker in ("protected-", "private-", "ln_", "evt-", "fictional-"))
        Path(path).write_text(output+"\n", encoding="utf-8")


def prepare_pair(env, scenario):
    post(env, "link_pair", link_input(env))
    fixture = paired_reference(env["id"], scenario)
    publish(env, {k:v for k,v in fixture.items() if k not in ("case_id","scope")})
    received = receive(env, "audit")
    assert receive(env, "audit")["version"] == received["version"]
    db, actor, settings = env["db"], env["actor"], env["app"].state.settings
    case = get_case(db, env["id"], actor)
    ctx = inputs.receipts(db, case, actor, settings)
    snapshot = preparation.prepare(db, env["id"], actor, ctx)
    path = env["path"].replace("deep-dive","automation")
    response = env["client"].get(path)
    assert response.status_code == 200 and response.json()["digest"] == snapshot["digest"]
    assert env["client"].get(path, headers=auth(env, "other")).json().get("packet") is None
    assert not snapshot["payments"]["roots"] and snapshot["payments"]["verified_cents"] is None
    assert all(d["status"] != "requested" for d in snapshot["requests"])
    assert received["investigation"]["questions"]["volume"]["status"] == "open"
    return snapshot


def test_mapping_preserves_the_volume_question(paired, receipt):
    snapshot = prepare_pair(paired, "mapping")
    proof = next(f for f in snapshot["packet"]["facts"] if f["kind"] == "paired")
    rows = proof["data"]["codes"]
    restored = {r["code"]:r["restored_ids"] for r in rows}
    assert restored == {"97530":2439, "97110":2876}
    assert all(row["volume"] == "unresolved" and row["line_change"] == 0 for row in rows)
    checks = snapshot["hypotheses"]["checks"]
    supported = sum(r["kind"] == "conversion" and r["status"] == "supported" for r in checks)
    assert supported == 6
    assert any(r["question"] == "volume" and r["status"] == "missing_evidence" for r in checks)
    receipt(paired, "mapping", dict(restored_ids=restored, conversion_checks_supported=supported,
                                   line_change=sum(r["line_change"] for r in rows),
                                   volume=rows[0]["volume"], next_action="Obtain final payer and service records."))


def test_replacement_compares_only_two_final_roots(paired, receipt):
    snapshot = prepare_pair(paired, "discrepancy")
    path = paired["path"].replace("deep-dive","payments")
    report = paired["client"].get(path).json()["payments"]
    assert report["status"] == snapshot["payments"]["status"] == "review_required"
    (group,) = report["groups"]
    roots = report["roots"]
    assert len({r["service_date"] for r in roots}) == 1
    qualifying = [r for r in roots if r["id"] in group["roots"]]
    excluded = [r["code"] for r in roots if r["id"] not in group["roots"]]
    assert [r["code"] for r in qualifying] == ["97110","97110"] and excluded == ["97530"]
    replaced = next(r for r in qualifying if r["events"][-1]["kind"] == "replaced")
    assert [e["code"] for e in replaced["events"]] == ["97530","97530","97110"]
    assert not group["can_confirm"] and group["decision"] is None
    assert report["confirmed_error_cents"] is report["recovered_cents"] is None
    assert report["verified_cents"] is None
    publish(paired)
    blocked = paired["client"].get(path)
    assert blocked.status_code == 403 and "amount_cents" not in blocked.text
    automation_path = paired["path"].replace("deep-dive","automation")
    revoked = paired["client"].get(automation_path)
    assert revoked.status_code == 403 and "facts" not in revoked.text
    draft_id = snapshot["requests"][0]["request_id"]
    assert paired["client"].post(automation_path+"/requests", json=dict(request_id=draft_id)).status_code == 403
    with pytest.raises(Forbidden):
        preparation.latest(paired["db"],paired["id"],paired["actor"])
    raw = paired_reference(paired["id"], "discrepancy")
    publish(paired, {k:v for k,v in raw.items() if k not in ("case_id","scope")})
    receipt(paired, "replacement", dict(
        qualifying_roots=len(qualifying), code=group["code"], excluded_same_day=excluded,
        event_chain=[dict(kind=e["kind"],code=e["code"]) for e in replaced["events"]],
        status_detail=group["reason"], confirmation_available=group["can_confirm"],
        verified_cents=report["verified_cents"], revoked_access_blocked=True,
        next_action="Review the two roots with the payer and check encounter evidence."))


def test_disagreement_hides_first_opinion_and_holds_the_amount(dive, receipt):
    sampled(dive)
    row = start(dive)
    post(dive, "review_vote", opinion(row), headers=auth(dive,"r2"))
    blind = read(dive,auth(dive,"r3"))
    assert blind["restricted"] and not blind["reviews"]["rounds"][0]["opinions"]
    outcome = post(dive,"review_vote",opinion(row,amount_check="disputed"),headers=auth(dive,"r3"))
    assert outcome["reviews"]["totals"]["disputed"] == 1
    current = read(dive)["reviews"]
    assert current["totals"]["verified_difference_cents"] is None
    receipt(dive, "disagreement", dict(
        private_first_opinion=blind["restricted"], opinions=len(current["rounds"][0]["opinions"]),
        disputed=current["totals"]["disputed"], verified_cents=current["totals"]["verified_difference_cents"],
        next_action="An independent adjudicator must resolve the conflicting opinions."))


def test_overdue_request_and_late_correction_reopen_only_the_affected_question(dive, receipt):
    now = datetime(2026, 4, 1, tzinfo=UTC)
    settings = dive["app"].state.settings
    settings["dive_clock"] = lambda: now
    post(dive,"request",dict(question_id="identifiers",status="draft",due_date="2026-03-28"))
    owner = dive["actor"]
    sup = owner | dict(sub="r3",roles=["administrator"])
    policy = settings | dict(routing_policy=dict(enabled=True, revision="1", supervisor="r3",
        roster=[dict(actor,available=True,capacity=5) for actor in (owner,sup)]))
    counters = deadlines.tick(dive["db"],sup,settings=policy,now=now)
    assert counters["overdue"] == 1
    assert deadlines.tick(dive["db"],sup,settings=policy,now=now)["notices"] == 0
    corrected = claims() | dict(source_version="v2", as_of="2026-04-02")
    target = next(item for item in corrected["lines"] if item["line_id"] == LINE)
    target["events"].append(event(5, "corrected", 6000, 3, decided_on=corrected["as_of"]))
    sampled(dive, dict(source_type="claims",version="v2",supersedes="v1",
                       available_at="2026-04-02T00:00:00Z",payload=corrected))
    prior = agree(dive)["totals"]
    assert prior["verified_lines"] == 1
    before = read(dive)["investigation"]["questions"]["identifiers"]
    now += timedelta(days=2)
    changed = receive(dive,"claims","v2")
    assert changed["reviews"]["totals"]["verified_difference_cents"] is None
    assert changed["reviews"]["rounds"][0]["prior_difference_cents"] == prior["verified_difference_cents"]
    assert changed["investigation"]["questions"]["identifiers"] == before
    assert receive(dive,"claims","v2")["version"] == changed["version"]
    # The receipt handler ties the new edition to its affected review. Replay cannot create more work.
    row = dive["db"].execute("""SELECT dependency,task_id FROM review_edition
        WHERE case_id=%s AND source='claims' AND sequence=2""", (dive["id"],)).fetchone()
    assert row and row[1] and row[0]["findings"] == ["volume"] and row[0]["claim_roots"] == [LINE]
    assert not reassessment.observe(dive["db"],dive["id"],owner,[row[0]],settings=settings,now=now)["tasks"]
    receipt(dive, "late_correction",dict(overdue=counters["overdue"],previously_verified_lines=prior["verified_lines"],
        current_verified_cents=changed["reviews"]["totals"]["verified_difference_cents"],
        affected=row[0]["findings"], identifier_review_preserved=True, duplicate_tasks=0,
        next_action="Recheck the superseded claim before relying on an amount."))
