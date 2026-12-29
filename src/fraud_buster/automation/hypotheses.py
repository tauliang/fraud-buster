"""Deterministic, non-dispositive checks. Each row answers one bounded question."""
from fractions import Fraction
from statistics import median

from fraud_buster.automation.packet import verify
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id

POLICY = "hypotheses.v1"
MISSING = "missing_evidence"
YES, NO, OPEN = "supported", "contradicted", "inconclusive"
CAPACITY = (
    ("staffing", "staff_hours", "required_hours"),
    ("schedule", "scheduled_hours", "required_hours"),
    ("service_dates", "documented_days", "service_days"),
    ("authorization", "authorized_units", "billed_units"),
)
LEDGER = {
    "payer_rules": "rule_version", "substitution": "substitutions", "splits": "split_lines",
    "duplicates": "possible_duplicates", "expansion": "expansion_units",
}
QUESTIONS = {
    "payer_rules": "Dated payer coverage supports reconciliation.",
    "substitution": "A correction moved paid activity to this code.",
    "splits": "Documented splits explain separate lines.",
    "duplicates": "Matching roots merit comparison. A shared day alone cannot establish duplication.",
    "expansion": "Growth is documented in the supplied evidence.",
}


def _judge(condition):
    return YES if condition else NO


def _change(values):
    if len(values) != 9 or None in values or not (base := median(values[:6])):
        return None
    return Fraction(sum(values[6:]), 3) / Fraction(base)


def evaluate(packet, *, overrides=(), payments=None):
    if not verify(packet):
        raise IntegrityFailure("The packet changed before hypothesis review")
    facts = {row["kind"]: row for row in packet["facts"]}
    checks = []

    def data(kind):
        return facts.get(kind, {}).get("data", {})

    def check(kind, required, status=MISSING, reason=None, *, source=None, row=None,
              calculation=None, contrary=()):
        row = row or {}
        keys = ["observations", *(source or [])]
        refs = [facts[k]["id"] for k in dict.fromkeys(keys) if k in facts]
        basis = dict(kind=kind, question="identifiers" if kind == "conversion" else "volume",
                     code=code, payer=row.get("payer"), program=row.get("program"),
                     month=row.get("month"), start_month=packet["start_month"],
                     end_month=packet["end_month"], scope=packet["scope"], policy=POLICY,
                     required=required, evidence_refs=refs, status=status,
                     contrary_refs=[facts[k]["id"] for k in contrary if k in facts],
                     reason=reason or ("Obtain " + ", ".join(required) + "."),
                     calculation=calculation or {})
        checks.append(basis | dict(id=canonical_id("hypothesis", basis)))

    traces = {r["code"]: r for r in data("paired").get("codes", [])}
    for code in packet["codes"]:
        primary = code == data("trigger")["code"]
        series = data("observations")["codes"][code]
        counts, units = _change(series["counts"]), _change(series["units"])
        comparison = data("comparison").get("codes", {}).get(code)
        trace = traces.get(code, {})
        required = ["aligned submission, conversion, publication and replay logs"]
        if not trace.get("handoffs"):
            check("conversion", required, source=["comparison"], calculation=comparison)
        for handoff in trace.get("handoffs", []):
            if not packet["start_month"] <= handoff["month"] <= packet["end_month"]:
                continue
            status, reason = OPEN, "Population or replay alignment is incomplete."
            if handoff["aligned"] and handoff["restored_ids"] is not None:
                status = _judge(handoff["stage"] == "conversion" and handoff["restored_ids"] > 0
                                and handoff["line_change"] == 0)
                reason = ("Replay restored servicing IDs without changing lines. Volume remains separate."
                          if status == YES else "No aligned evidence of a conversion repair this month.")
            check("conversion", required, status, reason, source=["paired"], row=handoff,
                  calculation=handoff, contrary=["paired"] if status == NO else [])

        peers = data("peers") if primary else {}
        paired = data("comparison").get("billers_including_index", {})
        required = ["complete same-code peer observations and exclusions"]
        if peers.get("complete"):
            check("peer_trend", required, _judge(2*peers["above_four"] > peers["complete"]),
                  "Compare the number above four times baseline with half of complete peers.",
                  source=["peers"], calculation=peers)
        elif paired.get("both_complete"):
            check("peer_trend", required, _judge(2*paired["both_growth"] > paired["both_complete"]),
                  "Compare joint growth with half of complete billers, including the index biller.",
                  source=["comparison"], calculation=paired)
        else:
            check("peer_trend", required)

        enroll = data("enrollment") if primary else {}
        for kind, key, other in (("enrollment", "members", "caseload"),
                                 ("caseload", "caseload", "members")):
            base, now = enroll.get("baseline_"+key), enroll.get(key)
            required = ["dated baseline and scoring "+key]
            if base and now is not None and counts:
                other_base, other_now = enroll.get("baseline_"+other), enroll.get(other)
                conflicting = (other_base and other_now is not None and
                               (other_now >= counts*other_base) != (now >= counts*base))
                check(kind, required, _judge(now >= counts*base),
                      "Compare proportional growth with scoring mean over baseline median.",
                      source=["enrollment"], calculation=dict(baseline=base, current=now,
                          lines_ratio=str(counts)), contrary=["enrollment"] if conflicting else [])
            else:
                check(kind, required)

        required = ["observed billing units for every month and line counts"]
        if counts and units:
            check("units", required, _judge(units != counts),
                  "Compare growth in billing units with growth in released lines.",
                  calculation=dict(units_ratio=str(units), lines_ratio=str(counts)))
        else:
            check("units", required)
        capacity = data("capacity") if primary else {}
        for kind, have, need in CAPACITY:
            required = [have.replace("_", " "), need.replace("_", " ")]
            if have in capacity and capacity.get(need, 0) > 0:
                check(kind, required, _judge(capacity[have] >= capacity[need]),
                      "Check whether available capacity covers the documented requirement.",
                      source=["capacity"], calculation={k: capacity[k] for k in (have, need)})
            else:
                check(kind, required)
        if "modifiers_valid" in capacity:
            check("modifiers", ["modifiers and dated payer rules"], _judge(capacity["modifiers_valid"]),
                  "Check the supplied modifier validation against the applicable rule.",
                  source=["capacity"], calculation=dict(valid=capacity["modifiers_valid"]))
        else:
            check("modifiers", ["modifiers and dated payer rules"])

        for kind, key in LEDGER.items():
            required = ["adjudicated roots and dated payer rules", key.replace("_", " ")]
            expansion = data("organization").get("expansion_documented") if primary else None
            if not trace.get("ledger"):
                if kind == "expansion" and expansion is not None:
                    check(kind, required, _judge(expansion), QUESTIONS[kind], source=["organization"],
                          calculation=dict(documented=expansion))
                else:
                    check(kind, required)
            for ledger in trace.get("ledger", []):
                value = ledger[key]
                if kind == "payer_rules" and ledger["unresolved"]:
                    status = OPEN
                elif value is None:
                    status = MISSING
                else:
                    status = _judge(bool(value))
                check(kind, required, status, QUESTIONS[kind] if status in (YES, NO) else None,
                      source=["paired"], row=ledger, calculation=ledger,
                      contrary=["organization"] if kind == "expansion" and expansion is not None
                      and bool(value) != expansion else [])
        if payments and "paired" in facts:
            # A later review may add evidence, never silently replace the original calculation.
            if set(payments["evidence_refs"]) != set(facts["paired"]["dependencies"]):
                raise IntegrityFailure("Refresh the packet for this payment edition")
            for group in payments["groups"]:
                if group["code"] == code:
                    check("payment_trace", ["current payer trace and encounter records"],
                          OPEN if group["reason"] in ("possible_repeat", "insufficient_linkage") else NO,
                          "Check the current trace and any recorded investigator decision.",
                          source=["paired"], row=group,
                          calculation=dict(group_id=group["id"], reason=group["reason"]))

    ids = {item["id"] for item in checks}
    if any(o.get("check_id") not in ids or not o.get("reason", "").strip()
           or not o.get("actor", "").strip() for o in overrides):
        raise ValueError("An override requires a current check, reviewer and reason")
    skipped = sum(row["status"] == MISSING for row in checks)
    return dict(case_id=packet["case_id"], packet_id=packet["packet_id"], policy=POLICY,
                checks=checks, overrides=list(overrides), metrics=dict(
                    applicable=len(checks), executed=len(checks)-skipped, skipped=skipped,
                    overrides=len(overrides), target_pct=80))
