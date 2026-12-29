"""Protected root traces, paid balances and human-only adjudication."""
from copy import deepcopy
import json
import pytest

from fraud_buster.automation import payments
from fraud_buster.contracts.errors import Forbidden
from tests.integration.deep_fixtures.paired import event, policy
from tests.unit.automation.test_packet import paired, context


def setup():
    ctx = paired("discrepancy")
    return ctx, ctx["paired_records"][0].payload["paired_review"]


def test_replaced_payment_has_one_final_balance_and_two_candidates_only():
    ctx, batch = setup()
    batch["lines"].append(deepcopy(batch["lines"][1]))
    report = payments.reconcile(ctx)
    assert report == payments.reconcile(ctx)
    roots = report["roots"]
    assert len(roots) == 3 and len(report["groups"]) == 1
    group = report["groups"][0]
    assert group["code"] == "97110" and group["reason"] == "possible_repeat"
    assert set(group["roots"]) == {r["id"] for r in roots if r["code"] == "97110"}
    corrected = next(r for r in roots if len(r["events"]) == 3)
    assert [e["kind"] for e in corrected["events"]] == ["submitted", "paid", "replaced"]
    assert [e["code"] for e in corrected["events"]] == ["97530", "97530", "97110"]
    assert corrected["net_paid_cents"] == 8000
    assert report["potential_exposure_cents"] == 8000 and report["verified_cents"] is None
    assert report["confirmed_error_cents"] is None and report["recovered_cents"] is None
    assert report["status"] == "review_required" and not group["can_confirm"]
    for marker in ["private-", "protected-", "ln_", "evt-", "synthetic-plan", "synthetic-program"]:
        assert marker not in json.dumps(report)
    assert "8000" not in json.dumps(payments.summary(report))
    assert "events" not in json.dumps(payments.summary(report))


@pytest.mark.parametrize("kind,cents,units,expected",[
    ("reversed",8000,0,0), ("reversed",2000,3,6000), ("corrected",4000,2,4000)])
def test_later_decisions_and_denial_replace_the_balance(kind, cents, units, expected):
    ctx, batch = setup()
    first, _, last = batch["lines"]
    first["events"][1] = event(2, "denied") | dict(code="97530")
    last["events"].append(event(3,kind,cents,units) | dict(code="97110"))
    last["encounter_key"] = "other"
    report = payments.reconcile(ctx)
    assert report["status"] == "reconciled" and report["verified_cents"] == 8000 + expected
    assert any(r["status"] == "denied" and r["net_paid_cents"] == 0 for r in report["roots"])
    if expected:
        assert report["groups"][0]["reason"] == "separate_encounters"


def test_documented_split_and_missing_encounter_are_different():
    ctx, batch = setup()
    _, a, b = batch["lines"]
    a["split_basis"] = b["split_basis"] = "approved"
    b.update(claim_key=a["claim_key"], line_key="second")
    report = payments.reconcile(ctx)
    assert report["groups"][0]["reason"] == "documented_split"
    assert report["verified_cents"] == 24000 and report["unresolved"] == 0
    b["encounter_key"] = None
    report = payments.reconcile(ctx)
    assert report["groups"][0]["reason"] == "insufficient_linkage"
    assert report["verified_cents"] is None and report["potential_exposure_cents"] is None


def test_unsupported_and_cross_payer_roots_cannot_assume_a_net():
    ctx, batch = setup()
    _, a, b = batch["lines"]
    b["payer"] = "other"
    batch["policies"].append(policy("97110", payer="other"))
    assert not payments.reconcile(ctx)["groups"]
    a["cross_payer_match"] = b["cross_payer_match"] = "private-candidate"
    report = payments.reconcile(ctx)
    assert report["status"] == "review_required" and report["verified_cents"] is None
    assert all(row["net_paid_cents"] is None for row in report["roots"] if row["code"] == "97110")
    assert report["unresolved"] == 2
    ctx["actor"]["data_scopes"] = []
    with pytest.raises(Forbidden):
        payments.reconcile(ctx)


def test_historical_gap_and_handoff_only_have_no_estimate():
    for ctx in [context(), paired()]:
        report = payments.reconcile(ctx)
        assert report["status"] == "unavailable" and report["gap"]
        assert report["verified_cents"] is None and report["roots"] == []


def test_later_edition_invalidates_an_old_confirmation():
    ctx, batch = setup()
    report = payments.reconcile(ctx)
    ref = ctx["paired_records"][0]
    newer = ref.model_copy(deep=True, update=dict(version="v2", supersedes="v1",
                                           available_at="2026-03-01T00:00:00Z"))
    newer.payload["paired_review"]["source_version"] = "v2"
    newer.payload["paired_review"]["lines"].pop()
    ctx.update(paired_records=[ref,newer], dispositions=[dict(group_id=report["groups"][0]["id"],
                                                               decision="confirmed_duplicate")])
    current = payments.reconcile(ctx)
    assert len(current["versions"]) == 2 and current["confirmed_error_cents"] is None
    assert not current["groups"] and current["verified_cents"] == 16000


def test_invalid_or_competing_payer_records_cannot_support_confirmation():
    from fraud_buster.deep_dive.registry import Reference
    from tests.integration.deep_fixtures.registry import reference
    from fraud_buster.deep_dive.source import SCOPE
    ctx, batch = setup()
    source = ctx["paired_records"][0]
    finding = dict(evidence_id=source.edition().evidence_id,
                   line_ids=[l["line_id"] for l in batch["lines"][1:]],
                   duplicate_line_id=batch["lines"][2]["line_id"])
    raw = reference(ctx["case_id"], SCOPE, source_type="audit", payer="synthetic-plan",
                    available_at="2026-02-01T00:00:00Z", payload=dict(payer_determinations=[finding]))
    ref = Reference.model_validate(raw)
    def group(records):
        return payments.reconcile(ctx | dict(payer_records=records))["groups"][0]
    assert group([ref])["can_confirm"]
    for changes in (dict(payer="other"),dict(payload=dict(payer_determinations=[None])),
                    dict(payload=dict(payer_determinations=[finding | dict(line_ids=[])]))):
        assert not group([ref.model_copy(update=changes)])["can_confirm"]
    with pytest.raises(Forbidden):
        group([ref.model_copy(update=dict(case_id='other'))])
    assert not group([ref, ref.model_copy(update=dict(finding_id="competing"))])["can_confirm"]
