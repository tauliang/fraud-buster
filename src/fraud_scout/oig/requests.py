"""Purposeful review samples and unsent, case-scoped evidence requests."""

import re
from collections import defaultdict
from datetime import date

from .administrative import _rows
from .release import identity


POLICY = "oig-purposeful-v1"
_ROUTING = ("payer", "account", "custodian", "authority", "due")
_TRANSPORT = {"A0100", "A0130", "T2001"}


def _questions(codes, zero):
    """Choose questions from the observed service family, never a case label."""
    if "T1019" in codes:
        return [
            "Which finalized submissions replace preliminary rows? Obtain the dated state account mapping, "
            "billing authorization and the applicable waiver scope for each month.",
            "Who was the actual worker? Reconcile visit logs, authorized hours, worker assignments and remittance.",
        ]
    if codes & _TRANSPORT:
        return [
            "Which broker, operator and payer contract covered each trip? Check ownership and successor accounts.",
            "Can dispatch logs, trip authorizations, driver assignments, pickup and destination records "
            "and member confirmations reconcile each reported trip to net remittance?",
        ]
    if "99214" in codes:
        return [
            "Which individual credentials and license dates applied at each service site?",
            "Can the facility reconcile rendering assignments and account changes with the active, "
            "terminated and encounter-only segments? Supply the dated crosswalk and payer dispositions.",
        ]
    if "H2010" in codes:
        return [
            "Did the biller change its servicing crosswalk or codes? Reconcile the facility affiliation, "
            "clinical roster, encounter IDs and payer dispositions on both sides of the change."
        ]
    if codes == {"D1999"}:
        return [
            "Which dentist rendered or ordered the service? Check the encounter, credential history, "
            "benefit program, claim adjustments and payer remittance against the enrollment end."
        ]
    if any(re.fullmatch(r"D[0-9]{4}", code) for code in codes):
        return [
            "Do repeated counts represent distinct services or duplicated joins? Obtain original lines, "
            "authorized member tokens, service dates, site, units, modifiers and claim versions.",
            "Trace the release joins, replacements, denials, adjustments and final settlement for each version.",
        ]
    if codes & {"S5000", "T1502", "T1003"}:
        return [
            "Could a carried-forward identifier explain the activity? Check dated worker assignments, "
            "orders, service termination, payer records and submission history."
        ]
    if "P9604" in codes:
        return [
            "Which reference lab handled each specimen? Trace collection, transport, lab orders, "
            "rendering fields and payer geography to the same encounter before counting paired codes."
        ]
    if codes & {"U0003", "U0005"}:
        return [
            "Which biller processed each order? Trace accession numbers, shared specimens, worker roles, "
            "payer jurisdiction and effective lab contracts across both directions of billing."
        ]
    if codes & {"00952", "J1885", "J2704"}:
        return [
            "Do medication administration and procedure lines describe the same encounter? Check the "
            "rendering assignment, dates, payer and source field mapping."
        ]
    if zero:
        return [
            "Could this be encounter-only reporting? Verify the provider in each role, benefit program, "
            "adjudication and actual remittance before attributing any payment."
        ]
    return [
        "Which provider performed each service? Reconcile the dated account, payer, "
        "original submissions, adjustments and final remittance."
    ]


def revise(draft, routing):
    """Apply trusted routing references while keeping the same unsent slot."""
    if not isinstance(routing, dict) or set(routing) - set(_ROUTING):
        raise ValueError("Unsupported routing field")
    for key, value in routing.items():
        if value is None:
            continue
        if not isinstance(value, str):
            raise ValueError("Expected a routing reference")
        if key == "due":
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError("Expected an ISO date")
        elif not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", value):
            raise ValueError("Use a routing reference")
    result = {**draft, **routing, "status": "draft", "sent": False}
    result["gaps"] = [k for k in _ROUTING if not result.get(k)]
    return result


def draft(tag, rows, questions, routing=None):
    """Slot is stable across edits. The case registry controls scope and reuse."""
    item = dict(
        slot=identity(["oig-record-request", tag, rows[0]["sha256"], rows[0]["ordinal"]]),
        questions=questions,
        period=[rows[0]["month"], rows[-1]["month"]],
        purpose="Verify provider attribution, service history and payer disposition.",
        instructions="An authorized reviewer must approve any outreach. Use a restricted channel for responses.",
        **dict.fromkeys(_ROUTING),
    )
    return revise(item, {} if routing is None else routing)


def _next(month):
    year, index = map(int, month.split("-"))
    return f"{year + (index == 12):04d}-{index % 12 + 1:02d}"


def _transitions(rows, codes, credentials):
    # Inspect a dated end of individual active status, the license-expiry
    # transition and first complete month thereafter. Other controls cover
    # a biller code switch and the end of observed transport activity.
    months = sorted({r["month"] for r in rows})
    if "99214" in codes:
        for start, end in credentials:
            if end:
                yield end[:7], "Active individual credential ends"
            if start:
                yield start[:7], "License status changes"
                yield _next(start[:7]), "Month following license change"
    if codes & _TRANSPORT:
        for month in months[-2:]:
            yield month, "Final observed transport months"
    if "H2010" in codes:
        last = max(r["month"] for r in rows if r["code"] == "H2010")
        if any(r["month"] == _next(last) and r["code"] != "H2010" for r in rows):
            yield last, "Final observed month of prior code"
            yield _next(last), "First month after code switch"


def _select(rows, codes, credentials):
    """Break ties by ascending service month, code and zero-based ordinal."""
    reasons = defaultdict(list)

    def mark(row, reason):
        if reason not in reasons[row["ordinal"]]:
            reasons[row["ordinal"]].append(reason)

    def peak(group, reason, key="lines"):
        if group:
            mark(max(group, key=lambda r: r[key]), reason)

    if len(rows) <= 24:
        for row in rows:
            mark(row, "All observations in a series of at most 24 rows")
        return reasons
    mark(rows[0], "First observation")
    mark(rows[-1], "Last observation")
    peak(rows, "Highest line count")
    peak([r for r in rows if r["cents"] is not None], "Highest reported total", "cents")
    peak([r for r in rows if r["cents"] == 0], "Highest line count with a zero total")
    for grade in ("earlier", "preliminary"):
        peak([r for r in rows if r["grade"] == grade], f"Highest line count in {grade} period")
    for month, reason in _transitions(rows, codes, credentials):
        eligible = [r for r in rows if r["month"] == month and r["cents"] is not None]
        for row in sorted(eligible, key=lambda r: -r["cents"])[:2]:
            mark(row, reason)
    for code in sorted(codes):
        peak([r for r in rows if r["code"] == code], "Highest line count for code")
    return reasons


def run(db):
    """Select review locators without modifying the complete source ledger."""
    credentials = defaultdict(list)
    for tag, start, end in db.execute("""
        select distinct tag,
          if(enrl_status_cd='69',enrl_start_dt::varchar,null),
          if(enrl_status_cd='03',enrl_end_dt::varchar,null)
        from enrollment join leads on trim(npi)=id and state_cd=state
        where split_part(prvdr_type_desc,' - ',1)='INDIVIDUAL' and enrl_status_cd in ('03','69')
        and 'enrollment' in (select source from editions where known_at<=as_of)
        order by 1,2,3
    """).fetchall():
        credentials[tag].append((start, end))
    by_tag = defaultdict(dict)
    for row in _rows(
        db,
        """
        select tag,sha256,ord as ordinal,role,period,mo as month,c as code,n as lines,
              if(isfinite(amt),round(amt*100)::bigint,null) as cents,
              if(m>=preliminary_from,'preliminary','earlier') as grade
        from h join leads using(tag,id) cross join editions
        where source='hcpcs' and known_at<=as_of and flag='selected' and period='after'
        order by tag,mo,c,ord
    """,
    ):
        records = by_tag[row.pop("tag")]
        if row != records.setdefault(row["ordinal"], row):
            raise ValueError("Conflicting source locator")
    output = {}
    for tag, records in by_tag.items():
        rows = list(records.values())
        codes = {row["code"] for row in rows}
        questions = _questions(codes, all(r["cents"] == 0 for r in rows))
        reasons = _select(rows, codes, credentials[tag])
        locators = [
            dict(records[ordinal], source="hcpcs", reasons=reasons[ordinal], question=questions[0])
            for ordinal in sorted(reasons)
        ]
        output[tag] = dict(
            policy=POLICY,
            selected=len(locators),
            source_rows=len(rows),
            locators=locators,
            draft=draft(tag, rows, questions),
            scope="Zero-based locators identify public aggregate rows. The full ledger is retained. "
            "This judgmental selection cannot estimate loss or support extrapolation.",
        )
    return output
