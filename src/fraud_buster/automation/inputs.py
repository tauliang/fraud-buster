"""Trusted adapters for ordinary aggregate attachments and the protected registry."""
from datetime import UTC, datetime
import json

from fraud_buster.api.auth import principal
from fraud_buster.automation.packet import COLUMNS, _origin, _time
from fraud_buster.cases.records import supplement_bytes
from fraud_buster.cases.service import authorize, review_role
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.deep_dive import registry
from fraud_buster.deep_dive.workspace import operate


def with_supplements(case, context):
    """Read explicit aggregate.v1 supplements only. No free text or raw attachment is copied."""
    person = principal(context["actor"])
    review_role(person)
    authorize(person, case)
    sources = dict(context.get("sources", {}))
    if case.get("supplements"):
        _, subject, window, _ = next(_origin(case))
        for item in case["supplements"]:
            applies = item["applicability_scope"]
            if (item["media_type"] != "application/json" or item["conflicts"] or
                    not item["known_at"] or not subject.get("npi") or
                    (applies["npi"], applies["program"], applies["provider_role"], applies["service"])
                    != (subject["npi"], subject["program"], subject["role"], subject["code"]) or
                    (applies["observation_start"] or "")[:7] != window["start_month"] or
                    (applies["observation_end"] or "")[:7] != window["end_month"]):
                continue
            when = max(item["known_at"], item["retrieved_at"])
            if _time(when) > _time(context["as_of"]):
                continue
            try:
                content = json.loads(supplement_bytes(item))
            except (ValueError, IntegrityFailure, RecursionError):
                continue
            if isinstance(content, dict) and content.get("contract") == "aggregate.v1":
                for kind in COLUMNS:
                    if isinstance(content.get(kind), dict):
                        sources.setdefault(kind, dict(scope=item["required_scopes"][0],
                            edition=item["supplement_id"], available_at=when, data=content[kind]))
    return context | dict(sources=sources)


def receipts(connection, case, actor, settings):
    """Read via the live deep-dive workspace so assignment, blinding and revocation still apply."""
    person = principal(actor)
    view = operate(connection, case["case_id"], person, settings)
    if view["restricted"]:
        raise Forbidden("The payment workspace requires an active assignment")
    classification = view["source"]["classification"]
    now = settings.get("dive_clock", lambda: datetime.now(UTC))()
    catalog = registry.approved(settings, person, case["case_id"], classification, now)
    requests = view["evidence"]["requests"]
    registry.require_scopes(person, requests)
    records = []
    for request in requests:
        if request["conflict"]:
            continue
        for entry in request["history"]:
            key = entry["evidence_id"]
            if key not in catalog or catalog[key].edition().evidence_id != key:
                raise Forbidden("Receipt authority changed. Reload the case.")
            if "paired_review" in catalog[key].payload:
                records.append(catalog[key])
    return dict(actor=person.model_dump(), case_id=case["case_id"], as_of=now.isoformat(),
                classification=classification, paired_records=records, codes=["97530", "97110"],
                restricted_requests=requests)
