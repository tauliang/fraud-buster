"""Isolated protected ledgers and handoffs for a pair of linked codes."""

from copy import deepcopy
import json
from uuid import uuid4

import pytest
from fraud_buster.deep_dive.registry import Reference
from fraud_buster.deep_dive.paired_review import review
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict
from tests.integration.deep_fixtures.paired import PAIR, paired_reference, policy, event

CASE = str(uuid4())


def sample(scenario="discrepancy"):
    return paired_reference(CASE, scenario)


def read(*records):
    return review(PAIR, [Reference.model_validate(r) for r in records], "synthetic")


def data(record):
    return record["payload"]["paired_review"]


def test_historical_replay_cannot_accept_simulated_evidence_or_infer_a_payer():
    empty = review(PAIR, [], "historical")
    assert empty["status"] == "unavailable" and empty["versions"] == []
    for row in empty["codes"]:
        assert row["identifiers"] == row["volume"] == "unresolved"
        assert row["net_paid_cents"] is row["possible_duplicates"] is None
        assert row["ledger"] == row["handoffs"] == []
    for scenario in ("mapping", "discrepancy"):
        ref = Reference.model_validate(sample(scenario))
        with pytest.raises(Forbidden):
            review(PAIR, [ref], "historical")
        with pytest.raises(ValueError):
            review(PAIR, [ref.model_copy(update=dict(classification="historical"))], "historical")
        assert review(PAIR, [], "historical") == empty


def test_mapping_restores_ids_without_resolving_volume_and_distinguishes_august():
    report = read(sample("mapping"))
    assert report["classification"] == "synthetic"
    for item, restored, lost, recovered in zip(
        report["codes"], [2439, 2876], [569, 700], [62, 72], strict=True
    ):
        assert item["identifiers"] == "mapping_restored"
        assert item["volume"] == "unresolved" and item["net_paid_cents"] is None
        assert item["first_change"] == dict(month="2022-12", stage="conversion", affected=lost)
        assert item["restored_ids"] == restored and item["line_change"] == 0
        aug = item["handoffs"][-1]
        assert aug["publication_usable"] == recovered and aug["recovery"] == "partial"
        assert aug["processed_on"]["conversion"] == "2023-10-02"
    assert len(report["limitations"]) >= 2


def test_replaced_code_counts_once_and_two_codes_on_same_encounter_are_allowed():
    ref = sample()
    a, b = read(ref)["codes"]
    assert a["identifiers"] == b["identifiers"] == "unresolved"
    assert a["net_paid_cents"] == 8000 and b["net_paid_cents"] == 16000
    assert a["possible_duplicates"] == 0 and b["possible_duplicates"] == 1
    assert b["ledger"][0]["substitutions"] == 1
    assert b["volume"] == "review_discrepancy"
    data(ref)["lines"].pop()
    a, b = read(ref)["codes"]
    assert a["possible_duplicates"] == b["possible_duplicates"] == 0
    assert b["ledger"][0]["last_decision"] == "2023-04-01"


@pytest.mark.parametrize("field", ["submission", "conversion", "publication", "replay"])
def test_missing_log_never_bridges_a_gap_or_assumes_a_replay(field):
    ref = sample("mapping")
    stages = data(ref)["handoffs"][0]["stages"]
    del stages[field]
    if field == "publication":
        del stages["replay"]
    row = read(ref)["codes"][0]
    assert row["identifiers"] == "unresolved"
    assert row["restored_ids"] is row["line_change"] is None
    if field in ("submission", "conversion"):
        assert row["first_change"]["month"] == "2023-01"


def test_non_aligned_populations_and_reversed_dates():
    ref = sample("mapping")
    path = data(ref)["handoffs"][0]["stages"]
    path["conversion"]["population"] = "other"
    assert read(ref)["codes"][0]["identifiers"] == "unresolved"
    path["conversion"]["processed_on"] = "2021-12-31"
    with pytest.raises(ValueError):
        read(ref)


def test_separate_payers_do_not_share_a_duplicate_key_or_expose_identifiers():
    ref = sample()
    payload = data(ref)
    payload["lines"][-1]["payer"] = "private-other"
    payload["policies"].append(policy("97110", payer="private-other"))
    report = read(ref)
    result = report["codes"][1]
    assert result["possible_duplicates"] == 0 and result["net_paid_cents"] == 16000
    assert len({row["payer"] for row in result["ledger"]}) == 2
    payload["lines"][1]["cross_payer_match"] = payload["lines"][2]["cross_payer_match"] = (
        "protected-match"
    )
    assert read(ref)["codes"][1]["net_paid_cents"] is None
    for value in (json.dumps(report), json.dumps(read(sample("mapping")))):
        for forbidden in (
            "private",
            CASE,
            "protected",
            "evt-",
            "ln_",
            "synthetic-plan",
            "synthetic-program",
            "patient_key",
            "claim_key",
            "line_id",
            "encounter_key",
            "source_record",
            "2022-12-01",
        ):
            assert forbidden not in value


@pytest.mark.parametrize(
    "change",
    [
        {"authorization_complete": False},
        {"linkage_approved": False},
        {"complete": False},
        {"end_exclusive": "2022-12-01"},
        {"version": None},
    ],
)
def test_no_amount_or_comparison_without_complete_approval_and_rules(change):
    ref = sample()
    data(ref)["policies"][1].update(change)
    item = read(ref)["codes"][1]
    assert item["net_paid_cents"] is item["possible_duplicates"] is None
    assert item["ledger"][0]["covered_units"] is None
    assert item["volume"] == "unresolved"


def test_denial_and_reversal_never_leave_a_duplicate_or_positive_balance():
    ref = sample()
    first, second, third = data(ref)["lines"]
    first["events"] = [first["events"][0], event(2, "denied") | dict(code="97530")]
    third["events"].append(event(3, "reversed", 8000) | dict(code="97110"))
    data(ref)["lines"].append(deepcopy(second))
    a, b = read(ref)["codes"]
    assert a["net_paid_cents"] == 0 and a["ledger"][0]["denied"] == 1
    assert b["net_paid_cents"] == 8000 and b["ledger"][0]["reversed"] == 1
    assert b["possible_duplicates"] == 0


def test_later_correction_supersedes_and_protects_prior_result():
    orig = sample()
    old = read(orig)
    replacement = deepcopy(orig)
    replacement.update(version="v2", supersedes="v1", available_at="2026-02-01T00:00:00Z")
    batch = data(replacement)
    batch["source_version"] = "v2"
    batch["lines"].pop()
    updated = read(orig, replacement, deepcopy(replacement))
    assert updated["codes"][1]["possible_duplicates"] == 0
    assert [(v["version"], v["current"]) for v in updated["versions"]] == [
        ("v1", False),
        ("v2", True),
    ]
    assert read(orig) == old
    with pytest.raises(IdempotencyConflict):
        read(replacement)
    with pytest.raises(Forbidden):
        read(orig, replacement | dict(case_id=str(uuid4())))


def test_split_lines_require_seen_evidence_and_distinct_roots():
    ref = sample()
    a, b, c = data(ref)["lines"]
    c.update(claim_key=b["claim_key"], line_key="second")
    assert read(ref)["codes"][1]["possible_duplicates"] == 1
    for line in (b, c):
        line["split_basis"] = "signed-split"
    result = read(ref)["codes"][1]
    assert result["possible_duplicates"] == 0 and result["ledger"][0]["split_lines"] == 2
    assert result["volume"] == "split_documented"
    b["events"][1]["previous"] = "other"
    assert read(ref)["codes"][1]["net_paid_cents"] is None


def test_approved_expansion_is_a_separate_observation_from_id_loss():
    ref = sample()
    data(ref)["lines"][0]["expansion_basis"] = "verified-staffing"
    a, b = read(ref)["codes"]
    assert a["volume"] == "expansion_documented" and a["identifiers"] == "unresolved"
    assert b["volume"] == "review_discrepancy"
    assert read(ref | dict(payload={}))["status"] == "unavailable"


def test_distinct_encounters_clear_a_repeat_but_missing_linkage_cannot():
    ref = sample()
    a, b, c = data(ref)["lines"]
    c["encounter_key"] = "protected-control"
    assert read(ref)["codes"][1]["possible_duplicates"] == 0
    c.update(encounter_key=None, split_basis="split", claim_key=b["claim_key"], line_key="second")
    b["split_basis"] = "split"
    assert read(ref)["codes"][1]["possible_duplicates"] == 1
    c["clinician_key"] = None
    assert read(ref)["codes"][1]["possible_duplicates"] is None


@pytest.mark.parametrize(
    "bad", [["97530"], ["97110", "97110"], ["97110", ""], ["97110", "1234567893"]]
)
def test_invalid_pairs_are_rejected(bad):
    with pytest.raises(ValueError):
        review(bad, [], "synthetic")


def test_one_binding_and_one_version_per_scope():
    ref = sample()
    with pytest.raises(Forbidden):
        read(ref | dict(question_id="identifiers"))
    with pytest.raises(ValueError):
        read(ref, ref | dict(source_record="other", finding_id="independent"))
    with pytest.raises(ValueError):
        read(ref | dict(available_at="2023-05-01T00:00:00Z"))
    with pytest.raises(ValueError):
        read(ref | dict(payload={"paired_review": data(ref) | dict(contract_version=1)}))
    with pytest.raises(ValueError):
        read(ref | dict(payload={"paired_review": data(ref) | dict(codes=["97110", "A0001"])}))


@pytest.mark.parametrize(
    "change",
    [
        "other_bill",
        "repeat_root",
        "policy_date",
        "other_code",
        "repeat_policy",
        "import_date",
        "modifier",
        "adjudication",
    ],
)
def test_incompatible_source_is_rejected(change):
    ref = sample()
    batch = data(ref)
    a, b, c = batch["lines"]
    if change == "other_bill":
        a["biller_key"] = "unrelated"
    elif change == "repeat_root":
        b.update(line_id=a["line_id"])
    elif change == "policy_date":
        batch["policies"][0]["effective_start"] = "2023-01-01"
    elif change == "other_code":
        batch["policies"].append(policy("B0001"))
    elif change == "repeat_policy":
        batch["policies"].append(policy("97110"))
    elif change == "import_date":
        a["events"][0]["decided_on"] = "2024-12-01"
    elif change == "modifier":
        a["modifiers"] = ["GP", "GP"]
    elif change == "adjudication":
        a["events"][1]["code"] = "97110"
    with pytest.raises(ValueError):
        read(ref)


def test_incomplete_replay_cannot_claim_to_restore_all_identifiers():
    ref = sample("mapping")
    stage = data(ref)["handoffs"][0]["stages"]["replay"]
    stage.update(usable=stage["lines"] - 5, missing=5)
    outcome = read(ref)["codes"][0]
    assert outcome["identifiers"] == "unresolved" and outcome["restored_ids"] == 2434


def test_unavailable_contributor_cannot_be_dropped_from_the_total():
    ref = sample()
    data(ref)["policies"].append(policy("97110", payer="unknown-payer", complete=False))
    result = read(ref)["codes"][1]
    assert result["net_paid_cents"] is None
    assert result["volume"] == "unresolved"
    assert any(row["unresolved"] for row in result["ledger"])
