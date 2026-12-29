"""As-of, masked provider context from case-specific operator approvals."""

import re
from datetime import date
from itertools import combinations
from typing import Annotated, Literal

from pydantic import Field, model_validator

from fraud_buster.cases.records import Strict
from fraud_buster.cases.service import review_role
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.deep_dive.payments import Day, validate
from fraud_buster.deep_dive.registry import Handle, Reference
from fraud_buster.deep_dive.source import SCOPE
from fraud_buster.detection.growth import month_index
from fraud_buster.investigations.entity_groups import RELATED_BASIS, member_groups
from fraud_buster.playbook.followup import reconcile
from fraud_buster.references.temporal import month_interval

_ACTIVE = {"enrollment", "reactivation"}
_LINKS = {"ownership", "affiliation"}
_INACTIVE = {"deactivation", "revocation"}
_Count = Annotated[int, Field(ge=0, le=10**9)]


class _Month(Strict):
    month: str
    lines: _Count
    related_lines: _Count | None = None


class _Comparison(Strict):
    code: str = Field(pattern=r"^[A-Z0-9]{5}$")
    before: _Month
    after: _Month


class _Fact(Strict):
    """One documented change, including any aggregate comparison covered by its approval."""

    contract_version: int = Field(ge=1, le=1)
    source: Literal[
        "payer_registry",
        "status_register",
        "waiver_register",
        "location_registry",
        "ownership_document",
        "affiliation_document",
    ]
    program: Literal["Medicaid", "Medicare"]
    role: Literal["billing", "servicing"]
    basis: Literal["exact_npi", "documented_ownership_or_control", "verified_affiliation"]
    kind: Literal[
        "enrollment",
        "reactivation",
        "deactivation",
        "exclusion",
        "revocation",
        "exception",
        "location_change",
        "ownership",
        "affiliation",
    ]
    effective_start: Day
    end_exclusive: Day | None
    available_on: Day
    exception_for: Handle | None = None
    comparison: _Comparison | None = None

    @model_validator(mode="after")
    def check(self):
        if self.end_exclusive and self.effective_start >= self.end_exclusive:
            raise ValueError("Invalid effective dates")
        expected = {
            "location_change": ("location_registry", "exact_npi"),
            "ownership": ("ownership_document", RELATED_BASIS),
            "affiliation": ("affiliation_document", "verified_affiliation"),
            "exception": ("waiver_register", "exact_npi"),
            "exclusion": ("status_register", "exact_npi"),
            "revocation": ("status_register", "exact_npi"),
        }.get(self.kind, ("payer_registry", "exact_npi"))
        if (self.source, self.basis) != expected:
            raise ValueError("Match basis and authority must support the change")
        if bool(self.exception_for) != (self.kind == "exception"):
            raise ValueError("Identify the exclusion to which the exception applies")
        if self.comparison:
            a, b = self.comparison.before, self.comparison.after
            if self.kind not in _ACTIVE | _LINKS or month_index(b.month) != month_index(a.month) + 1:
                raise ValueError("Use neighboring service months for the change")
            for row in (a, b):
                if (row.related_lines is not None) != (self.kind in _LINKS):
                    raise ValueError("Peer activity requires a verified relationship")
        return self


def documented_relationship(groups, subject, related, fact_id):
    """Operator adapter for a verified build_entity_groups result, never client input."""
    index = member_groups(groups)
    fact = next((f for f in groups["evidence"] if f["fact_id"] == fact_id), None)
    if (
        not fact
        or subject not in index
        or index[subject] != index.get(related)
        or {subject, related} != {fact["npi_a"], fact["npi_b"]}
        or subject == related
        or fact["status"] != "documented"
        or "billing" not in fact["roles"]
        or fact["match_basis"] != "exact_npi"
        or not any(
            group["group_id"] == index[subject] and fact_id in group["evidence_ids"]
            for group in groups["groups"]
        )
    ):
        raise ValueError("A direct, documented and undisputed billing relationship is required")
    return dict(
        contract_version=1,
        kind="ownership",
        source="ownership_document",
        program=fact["program"],
        role="billing",
        basis=RELATED_BASIS,
        effective_start=fact["start"],
        end_exclusive=fact["end"],
        available_on=fact["known_at"],
    )


def _editions(records, person, case_id, classification, cutoff):
    """Filter on knowledge first. Future corrections cannot alter an earlier replay."""
    rows = []
    for ref in records:
        if (
            not isinstance(ref, Reference)
            or ref.case_id != case_id
            or ref.classification != classification
        ):
            raise Forbidden("Provider approval is outside this case")
        if (
            ref.source_type != "audit"
            or ref.question_id != "volume"
            or "provider_context" not in ref.payload
        ):
            continue
        if ref.available_at[:10] > cutoff:
            continue
        person.require_scope(ref.scope.model_dump())
        if not re.fullmatch(r"v[1-9][0-9]{0,5}", ref.version):
            raise ValueError("Use a non-identifying provider version such as v1")
        rows.append(ref)
    chain = []
    for ref in sorted(rows, key=lambda r: (r.available_at, r.finding_id, r.version, r.source_record)):
        edition = ref.edition()
        if not reconcile(chain, edition):
            continue
        fact = validate(_Fact, ref.payload["provider_context"])
        if fact.available_on > ref.available_at[:10]:
            raise ValueError("An approval cannot precede its evidence")
        # Cross-program and servicing-role facts require separate authority.
        person.require_scope(
            ref.scope.model_dump() | {"program": fact.program, "provider_role": fact.role}
        )
        chain.append({"finding": edition})
        yield ref, fact


def _event(ref, fact, start, end, current, number):
    a, b = fact.effective_start, fact.end_exclusive or date.max.isoformat()
    relation = "expired" if b <= start else "later_context" if a >= end else "overlap"
    if not current:
        status = "superseded"
    elif fact.program != "Medicaid":
        status = "other_program"
    elif fact.role != "billing":
        status = "other_role"
    elif relation != "overlap":
        status = relation
    else:
        status = "context"
    learned = ref.available_at[:10]
    boundary = sorted({d[:7] for d in (a, b) if start < d < end and d[-2:] != "01"})
    return dict(
        event=f"Event {number}",
        kind=fact.kind,
        source=fact.source,
        version=ref.version,
        effective_start=a,
        end_exclusive=fact.end_exclusive,
        available_on=fact.available_on,
        learned_on=learned,
        program=fact.program,
        role=fact.role,
        basis=fact.basis,
        relation=relation,
        status=status,
        current=current,
        knowledge="learned_later" if learned >= end else "known_by_period_end",
        conflict=False,
        boundary_months=boundary,
    )


def _compare(event, fact, start, end):
    comp = fact.comparison
    if not comp or event["status"] != "context":
        return None
    a, b = comp.before, comp.after
    lower, upper = month_interval(a.month)[0].isoformat(), month_interval(b.month)[1].isoformat()
    if lower < start or upper > end or upper > event["learned_on"]:
        return None
    if fact.kind in _LINKS:
        if fact.effective_start > lower or (fact.end_exclusive and fact.end_exclusive < upper):
            return None
        opposite = (b.lines - a.lines) * (b.related_lines - a.related_lines) < 0
        label = "possible_redistribution" if opposite else "no_opposing_change"
    else:
        if fact.effective_start[:7] != b.month:
            return None
        label = "increased_activity" if b.lines > a.lines else "no_increase"
    return dict(
        event=event["event"],
        code=comp.code,
        before=a.model_dump(),
        after=b.model_dump(),
        interpretation=label,
        alternatives=[
            "Changes in caseload or staffing",
            "Changes in reporting or billing arrangements",
            "A change in payer mix",
        ],
    )


def timeline(
    person, case_id, classification, *, cutoff, records=(), start_month="2022-06", end_month="2023-02"
):
    """Project only scoped registry editions at an inclusive UTC day cutoff."""
    review_role(person)
    person.require_scope(SCOPE)
    day = cutoff if type(cutoff) is date else date.fromisoformat(cutoff)
    start = month_interval(start_month)[0].isoformat()
    end = month_interval(end_month)[1].isoformat()
    if start >= end:
        raise ValueError("Reversed service period")
    rows = list(_editions(records, person, case_id, classification, day.isoformat()))
    latest = {r.finding_id: r.version for r, _ in rows}
    rows.sort(key=lambda v: (v[1].effective_start, v[0].available_at, v[0].finding_id))
    events = [
        _event(ref, fact, start, end, ref.version == latest[ref.finding_id], i)
        for i, (ref, fact) in enumerate(rows, 1)
    ]
    active = [i for i, e in enumerate(events) if e["status"] == "context"]

    def overlaps(left, right):
        return max(start, left.effective_start, right.effective_start) < min(
            end, left.end_exclusive or end, right.end_exclusive or end
        )

    for i, j in combinations(active, 2):
        a, b = rows[i][1], rows[j][1]
        kinds = {a.kind, b.kind}
        if kinds & _ACTIVE and kinds & _INACTIVE and overlaps(a, b):
            events[i].update(conflict=True, status="conflict")
            events[j].update(conflict=True, status="conflict")
    for i in active:
        waiver = rows[i][1]
        if waiver.kind == "exception":
            matched = any(
                rows[j][0].finding_id == waiver.exception_for
                and rows[j][1].kind == "exclusion"
                and overlaps(waiver, rows[j][1])
                for j in active
            )
            events[i]["status"] = "exception_review" if matched else "unmatched_exception"

    requests = []
    if not any(rows[i][1].kind in _ACTIVE | _INACTIVE for i in active):
        requests.append("Request dated Medicaid payer enrollment and reactivation records.")
    if any(e["conflict"] for e in events):
        requests.append("Request source corrections for the conflicting enrollment periods.")
    if not any(rows[i][1].kind in _LINKS for i in active):
        requests.append(
            "Request verified ownership or affiliation documents and their effective dates."
        )
    if not any(rows[i][1].kind == "exclusion" for i in active):
        requests.append("Request program-specific status history and any documented exceptions.")
    comparisons = [result for i in active if (result := _compare(events[i], rows[i][1], start, end))]
    conflict = any(e["conflict"] for e in events)
    return dict(
        status="conflict" if conflict else "context" if active else "unavailable",
        cutoff=day.isoformat(),
        events=events,
        comparisons=comparisons,
        requests=requests,
        limitations=[
            "Shared locations and billing patterns cannot establish ownership or a transfer.",
            "Review dated exceptions against their terms. An exception does not clear an exclusion.",
            "Medicare actions alone cannot establish Medicaid status. Missing history remains unknown.",
        ],
    )
