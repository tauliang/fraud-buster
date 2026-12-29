"""Synthetic provider history. No provider identities enter the rendering."""

import json
from datetime import date
from uuid import uuid4

import pytest

from integration.deep_fixtures.registry import reference
from fraud_buster.api.auth import principal
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict
from fraud_buster.deep_dive.provider_context import timeline, documented_relationship
from fraud_buster.deep_dive.registry import Reference
from fraud_buster.deep_dive.source import SCOPE

CASE = str(uuid4())
ACTOR = principal(
    dict(
        sub="reviewer",
        roles=["reviewer"],
        data_scopes=[SCOPE, SCOPE | dict(program="Medicare"), SCOPE | dict(provider_role="servicing")],
    )
)
ENROLL = dict(
    contract_version=1,
    source="payer_registry",
    program="Medicaid",
    role="billing",
    basis="exact_npi",
    kind="enrollment",
    effective_start="2022-06-01",
    end_exclusive=None,
    available_on="2022-05-01",
)
BEFORE = dict(month="2022-11", lines=90)
AFTER = dict(month="2022-12", lines=450)


def record(event=ENROLL, key="hidden-key", known="2023-03-01", **fields):
    data = reference(
        CASE,
        SCOPE,
        source_type="audit",
        question_id="volume",
        finding_id=key,
        source_record="private-" + key,
        available_at=known + "T10:00:00Z",
        payload={"provider_context": event},
    )
    return Reference.model_validate(data | fields)


def view(*rows, cutoff="2023-04-01", actor=ACTOR):
    return timeline(actor, CASE, "synthetic", records=rows, cutoff=cutoff)


def test_public_hcpcs_does_not_imply_any_enrollment_or_relationship():
    public = view(record(payload={}), record(known="2024-01-01"))
    assert public["events"] == public["comparisons"] == []
    assert public["status"] == "unavailable"
    assert "enrollment" in " ".join(public["requests"])
    assert "payer" in " ".join(public["requests"])
    assert "ownership" in " ".join(public["limitations"])


def test_as_of_replay_is_exact_after_later_correction_and_masks_private_metadata():
    original = record()
    correction = record(
        ENROLL | dict(kind="deactivation"),
        known="2023-06-01",
        version="v2",
        supersedes="v1",
        source_record="private-npi-1234567893",
    )
    first = view(original)
    assert first == view(correction, original, original, cutoff=date(2023, 4, 1))
    report = view(correction, original, cutoff="2023-06-01")
    assert report["status"] == "context"
    assert [(e["kind"], e["current"]) for e in report["events"]] == [
        ("enrollment", False),
        ("deactivation", True),
    ]
    current = report["events"][-1]
    assert (current["source"], current["version"]) == ("payer_registry", "v2")
    assert (current["available_on"], current["learned_on"]) == ("2022-05-01", "2023-06-01")
    assert current["relation"] == "overlap" and current["knowledge"] == "learned_later"
    for secret in ("hidden-key", "private", CASE, "1234567893", "synthetic-custodian"):
        assert secret not in json.dumps(report)
    with pytest.raises(IdempotencyConflict):
        view(correction, cutoff="2023-06-01")


def test_conflicts_require_overlap_in_the_same_program_and_role():
    base = record()
    later = record(
        ENROLL | dict(kind="revocation", source="status_register", effective_start="2023-03-01"),
        "later",
    )
    inactive = record(ENROLL | dict(kind="deactivation", effective_start="2022-12-15"), "inactive")
    medicare = record(
        ENROLL | dict(program="Medicare", kind="revocation", source="status_register"), "other"
    )
    role = record(ENROLL | dict(role="servicing", kind="deactivation"), "different")
    assert view(base, later, medicare, role)["status"] == "context"
    result = view(base, later, inactive, medicare, role)
    assert result["status"] == "conflict"
    assert sum(e["conflict"] for e in result["events"]) == 2
    assert {e["status"] for e in result["events"]} == {
        "later_context",
        "other_program",
        "other_role",
        "conflict",
    }
    assert next(
        e for e in result["events"] if e["status"] == "conflict" and e["kind"] == "deactivation"
    )["boundary_months"] == ["2022-12"]


def test_exception_requires_a_live_same_program_exclusion_and_review():
    exclusion = record(ENROLL | dict(kind="exclusion", source="status_register"), "excluded")
    waiver = ENROLL | dict(
        kind="exception",
        source="waiver_register",
        exception_for="excluded",
        effective_start="2022-10-01",
        end_exclusive="2023-01-01",
    )
    assert view(record(waiver))["events"][0]["status"] == "unmatched_exception"
    result = view(exclusion, record(waiver))
    assert {e["status"] for e in result["events"]} == {"context", "exception_review"}
    assert (
        view(exclusion, record(waiver | dict(program="Medicare")))["events"][-1]["status"]
        == "other_program"
    )
    assert (
        view(
            exclusion, record(waiver | dict(end_exclusive="2022-06-01", effective_start="2022-04-01"))
        )["events"][0]["relation"]
        == "expired"
    )


@pytest.mark.parametrize("kind", ["enrollment", "reactivation"])
def test_possible_new_activity_uses_adjacent_months_and_alternatives(kind):
    event = ENROLL | dict(
        kind=kind,
        effective_start="2022-12-01",
        comparison=dict(code="A0001", before=BEFORE, after=AFTER),
    )
    report = view(record(event))
    row = report["comparisons"][0]
    assert row["before"]["lines"] == 90 and row["after"]["lines"] == 450
    assert row["interpretation"] == "increased_activity"
    assert len(row["alternatives"]) >= 2
    assert view(record(event), record(ENROLL | dict(kind="deactivation"), "b"))["comparisons"] == []


def test_legitimate_colocation_and_expired_control_do_not_establish_a_transfer():
    address = record(ENROLL | dict(kind="location_change", source="location_registry"))
    assert view(address)["comparisons"] == []
    with pytest.raises(ValueError):
        view(record(ENROLL | dict(kind="ownership", basis="shared_address")))
    change = dict(
        code="A0001", before=BEFORE | dict(related_lines=450), after=AFTER | dict(related_lines=90)
    )
    linked = ENROLL | dict(
        kind="ownership",
        source="ownership_document",
        basis="documented_ownership_or_control",
        comparison=change,
    )
    assert view(record(linked))["comparisons"][0]["interpretation"] == "possible_redistribution"
    assert view(record(linked | dict(end_exclusive="2022-11-01")))["comparisons"] == []
    assert view(record(linked | dict(end_exclusive="2022-12-15")))["comparisons"] == []
    affiliate = linked | dict(
        kind="affiliation", source="affiliation_document", basis="verified_affiliation"
    )
    assert view(record(affiliate))["comparisons"]
    with pytest.raises(ValueError):
        view(record(linked | dict(source="location_registry")))


def test_relationship_adapter_needs_a_direct_supported_pair_in_a_non_disputed_group():
    left, right, other = "1000000004", "1234567893", "1999999984"
    fact = dict(
        fact_id="a" * 64,
        npi_a=left,
        npi_b=right,
        status="documented",
        roles=["billing"],
        start="2021-01-01",
        end=None,
        known_at="2022-06-30",
        program="Medicaid",
        release_date="2022-06-15",
        match_basis="exact_npi",
    )
    group = dict(members=[left, right, other], evidence_ids=[fact["fact_id"]], group_id="masked")
    frozen = dict(groups=[group], evidence=[fact])
    evidence = documented_relationship(frozen, left, right, fact["fact_id"])
    assert evidence["effective_start"] == "2021-01-01"
    assert evidence["basis"] == "documented_ownership_or_control"
    assert view(record(evidence))["events"][0]["kind"] == "ownership"
    for sample, peer in [
        (frozen, other),
        (frozen | dict(groups=[]), right),
        (frozen | dict(evidence=[fact | dict(status="disputed")]), right),
    ]:
        with pytest.raises(ValueError):
            documented_relationship(sample, left, peer, fact["fact_id"])


@pytest.mark.parametrize(
    "override",
    [
        dict(effective_start="2022-06-10", end_exclusive="2022-06-10"),
        dict(available_on="2023-08-01"),
        dict(contract_version=2),
        dict(kind="exception", source="waiver_register"),
        dict(kind="ownership"),
        dict(basis="address"),
        dict(comparison=dict(code="A0001", before=BEFORE, after=AFTER | dict(month="2023-01"))),
        dict(comparison=dict(code="A0001", before=BEFORE, after=AFTER | dict(related_lines=2))),
        dict(secret="sensitive-alias"),
    ],
)
def test_reject_unverified_links_or_incompatible_data_without_echo(override):
    with pytest.raises(ValueError) as error:
        view(record(ENROLL | override))
    assert "sensitive-alias" not in str(error.value)


def test_case_classification_and_access_must_match_each_source():
    denied = principal(dict(sub="reviewer", roles=["reviewer"], data_scopes=[]))
    with pytest.raises(Forbidden):
        view(record(), actor=denied)
    for item in [
        record(classification="historical"),
        record(case_id=str(uuid4())),
        record(scope=SCOPE | dict(dataset="enrollment")),
    ]:
        with pytest.raises(Forbidden):
            view(item)
    with pytest.raises(ValueError):
        view(cutoff="2023-02-29")


def test_cross_program_scope_required_and_version_never_used_as_identifier():
    single = principal(dict(sub="reviewer", roles=["analyst"], data_scopes=[SCOPE]))
    with pytest.raises(Forbidden):
        view(record(ENROLL | dict(program="Medicare")), actor=single)
    with pytest.raises(ValueError, match="non-identifying"):
        view(record(version="case-1000000004"))
    with pytest.raises(ValueError, match="Reversed"):
        timeline(ACTOR, CASE, "synthetic", cutoff="2023-03-01", end_month="2022-05")


def test_comparison_must_use_complete_months_around_the_change():
    comparison = dict(code="A0001", before=BEFORE, after=AFTER)
    assert not view(record(ENROLL | dict(comparison=comparison)))["comparisons"]
    nov = ENROLL | dict(effective_start="2022-12-01", comparison=comparison)
    report = view(record(nov, known="2022-12-15"))
    assert not report["comparisons"]
    assert report["events"][0]["knowledge"] == "known_by_period_end"
    with pytest.raises(ValueError):
        view(record(ENROLL | dict(comparison=comparison | dict(after=AFTER | dict(related_lines=2)))))
