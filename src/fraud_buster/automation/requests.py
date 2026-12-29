"""Prepare unsent, minimum-necessary requests without mutating tracked records."""
from datetime import date, timedelta
from collections import defaultdict

from fraud_buster.api.auth import principal
from fraud_buster.automation.packet import verify
from fraud_buster.cases.records import supplement_bytes
from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import registry

PURPOSE = {
    "identifiers": "Where did usable servicing identifiers disappear?",
    "volume": "Which documented changes explain the increase in service volume?",
}
PROTECTED = {
    "identifiers": "Submission counts, servicing IDs, conversion logs, publication filters and replay counts.",
    "volume": "Final adjudicated claims, corrections, units, modifiers, payer rules, encounters and dated clinical support.",
}
ORDINARY = {
    "identifiers": "Published counts by handoff, conversion specifications and missing-value definitions.",
    "volume": "Aggregate line counts, unit definitions and dated changes to the reporting population.",
}


def ordinary_fields(row):
    """Only nonprotected summaries can move into ordinary case tracking."""
    if row["channel"] != "ordinary":
        raise ValueError("Use the protected registry")
    return dict(question=row["tracking_question"], records=row["records"],
                owner=row["owner"], due_date=row["due_date"])


def _tracked(row, context):
    if row["channel"] == "ordinary":
        return next((item for item in context.get("case", {}).get("evidence_requests", [])
                     if item["question"] == row["tracking_question"]), None)
    return next((item for item in context.get("restricted_requests", [])
                 if item["question_id"] == row["question"]), None)


def _validate(tracked, row, context):
    errors = row["exceptions"]
    responding = tracked["status"] in ("received", "resolved")
    if row["channel"] == "restricted":
        registry.require_scopes(principal(context["actor"]), [tracked])
        if tracked.get("conflict"):
            errors.append("conflicting_response")
        # Approved received editions have already been checked by workspace.operate.
        if responding and not (tracked["history"] and tracked["access_basis"]):
            errors.append("unverified_response")
    elif responding:
        attachments = {s["supplement_id"]: s for s in context["case"].get("supplements", [])}
        ids = tracked.get("response_ids")
        if not ids or not set(ids) <= attachments.keys():
            errors.append("unverified_response")
            return
        for key in ids:
            item = attachments[key]
            for scope in item["required_scopes"]:
                principal(context["actor"]).require_scope(scope)
            supplement_bytes(item)
            if item["conflicts"]:
                errors.append("conflicting_response")


def prepare(packet, hypotheses, context):
    if not verify(packet) or hypotheses["packet_id"] != packet["packet_id"]:
        raise IntegrityFailure("Use the current packet to prepare requests")
    pins = {f["id"] for f in packet["facts"]}
    groups = defaultdict(dict)
    for check in hypotheses["checks"]:
        if not set(check["evidence_refs"]) <= pins:
            raise IntegrityFailure("Request cites unknown evidence")
        if (check["status"] in ("missing_evidence", "inconclusive") or check["contrary_refs"]
                or check["kind"] == "duplicates" and check["status"] == "supported"):
            groups[check["question"]][check["id"]] = check

    # One active slot per question and authorized window in the native registry.
    restricted = "restricted_requests" in context or (
        {"97530","97110"} <= set(packet["codes"]) and packet["scope"]["cohort"] == "deep-dive-97530")
    channel = "restricted" if restricted else "ordinary"
    drafts = []
    for question, checks in sorted(groups.items()):
        policy = context.get("custodians", {}).get(question) or {}
        start, end = packet["start_month"], packet["end_month"]
        codes = sorted({c["code"] for c in checks.values()})
        purpose = PURPOSE[question]
        identity = canonical_id("request_slot_v1", dict(case_id=packet["case_id"], scope=packet["scope"],
            question=question, channel=channel, start_month=start, end_month=end))
        fields = sorted({field for check in checks.values() for field in check["required"]})
        due = date.fromisoformat(packet["as_of"][:10]) + timedelta(days=policy.get("days", 10))
        record = (PROTECTED if restricted else ORDINARY)[question]
        if restricted:
            record += " Review " + ", ".join(fields) + "."
        row = dict(request_id=identity, question_id=question, question=question, purpose=purpose,
                   tracking_question=f"{purpose} {start} through {end} [{identity[:12]}]",
                   channel=channel, codes=codes, start_month=start, end_month=end,
                   records=f"{', '.join(codes)} · {start} through {end}. {record}",
                   owner=policy.get("owner") or context.get("owner") or context.get("case", {}).get("assignee"),
                   custodian=policy.get("custodian"), due_date=due.isoformat(),
                   access_basis=policy.get("access_basis"), check_ids=sorted(checks),
                   evidence_refs=sorted({r for c in checks.values() for r in c["evidence_refs"]}),
                   status="draft", exceptions=[], native_id=None, corrected=False)
        tracked = _tracked(row, context)
        if tracked:
            _validate(tracked, row, context)
            row["native_id"] = tracked.get("request_id")
            row["status"] = tracked["status"]
            for name in ("owner", "due_date", "access_basis", "custodian", "records"):
                if name == "records" and restricted:
                    continue  # The registry's fixed description is not an analyst edit.
                if tracked.get(name):
                    row["corrected"] |= row[name] != tracked[name]
                    row[name] = tracked[name]
        for key in ("owner", "custodian", "access_basis"):
            if not (row[key] or "").strip():
                row["exceptions"].append("missing_"+key)
        row["usable"] = not row["exceptions"]
        if not row["usable"]:
            row["action"] = "Resolve ownership, approval or response conflicts before proceeding."
        elif row["status"] != "draft" or row["native_id"]:
            row["action"] = "Review the existing request and preserve its recorded status."
        else:
            row["action"] = "Review and save this unsent draft. Record authorized outreach separately."
        drafts.append(row)
    return drafts


def metrics(drafts):
    return dict(applicable=len(drafts), usable=sum(d["usable"] for d in drafts), target_pct=95,
                missing_fields=sum(e.startswith("missing_") for d in drafts for e in d["exceptions"]),
                corrections=sum(d["corrected"] for d in drafts),
                duplicate_drafts=len(drafts)-len({d["request_id"] for d in drafts}),
                rejected=sum(not d["usable"] or d["status"] == "blocked" for d in drafts))
