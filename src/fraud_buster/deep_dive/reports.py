"""Freeze a restricted draft beside a separately constructed, aggregate-only summary."""
from datetime import datetime
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.catalog import NotFound
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import registry, reviews, comparison, paired_brief
from fraud_buster.playbook.followup import checkpoint


class Recommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    action: Literal["resolve","seek_records","request_correction","continue_review","prepare_escalation"]
    question_id: Literal["identifiers","volume","both"]
    owner: str = Field(min_length=1,max_length=128)
    rationale: str = Field(min_length=1,max_length=500)
    procedure: str = Field(default="",max_length=240)


def recommend(state, params, context):
    draft = Recommendation.model_validate(params)
    keys = state["questions"] if draft.question_id == "both" else [draft.question_id]
    decisions = state.get("decisions", {})
    if draft.action == "prepare_escalation" and not draft.procedure:
        raise ValueError("Identify the applicable program procedure")
    if draft.action == "resolve" and any(
        decisions.get(key, {}).get("outcome") not in {"reporting_defect","supported_service"}
        or state["questions"][key]["status"] not in {"data_defect","explained"}
        for key in keys
    ):
        raise ValueError("A supported explanation is required for each selected question")
    if draft.action == "request_correction" and not any(
        decisions.get(k,{}).get("outcome") in {"reporting_defect","billing_error"} for k in keys
    ):
        raise ValueError("Document a finding before requesting correction")
    if any(reviews.project(state, context)["totals"][k] for k in ("disputed","pending")) and (
        draft.action == "resolve" and "volume" in keys
    ):
        raise ValueError("Finish the outstanding checks before resolving volume")
    state["recommendation"] = draft.model_dump()


def followup(state, now):
    events = []
    for request in state["requests"]:
        for item in request["history"]:
            finding = registry._edition(item)
            if finding.outcome is None:
                finding = finding.model_copy(update={"outcome":"unresolved"})
            events.append(dict(finding=finding, received_at=datetime.fromisoformat(item["received_at"]),
                               actor="registry"))
    rows = []
    for review in state.get("reviews", []):
        if not review["disclosed_at"]:
            continue
        disclosed = datetime.fromisoformat(review["disclosed_at"])
        points = []
        for days in (90,180,None):
            frame = checkpoint(dict(identifiers="ID coverage", volume="Billing growth"),
                               events, disclosed, now, days)
            sources = [s for q in frame["items"] for s in q["sources"]]
            points.append(dict(days=days, status=frame["status"], due_at=frame["due_at"],
                               cutoff=frame["cutoff"],
                               editions=sorted(s["source_type"]+" "+s["version"] for s in sources),
                               corrections=sum(bool(s["supersedes"]) for s in sources
                                               if datetime.fromisoformat(s["received_at"]) > disclosed)))
        rows.append(dict(line_id=review["line_id"], disclosed_at=review["disclosed_at"], checkpoints=points))
    return rows


class Summary(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    classification: Literal["historical","synthetic"]
    action: Literal["resolve","seek_records","request_correction","continue_review","prepare_escalation"]
    questions: dict[Literal["identifiers","volume"],Literal["open","blocked","contested","explained",
                     "data_defect","concern","reporting_defect","billing_error","supported_service",
                     "missing_evidence","investigation_needed"]]
    verified_lines: int = Field(ge=0)
    verified_difference_cents: int | None
    unresolved_requests: int = Field(ge=0,le=2)
    renewed_review: bool
    paired: paired_brief.Leadership | None = None
    draft: Literal[True] = True
    scope: Literal["Examined lines only. Loss and intent unconfirmed."] = "Examined lines only. Loss and intent unconfirmed."


def redact(record):
    review = record["reviews"]
    totals = review["totals"]
    try:
        outcomes = {k:review["decisions"].get(k,{}).get("outcome",record["questions"][k]["status"])
                    for k in ("identifiers","volume")}
        fields = {"paired": paired_brief.redact(record["paired"])} if "paired" in record else {}
        return Summary(**fields,classification=record["source"]["classification"],
                       action=record["recommendation"]["action"], questions=outcomes,
                       verified_lines=totals["verified_lines"],
                       verified_difference_cents=totals["verified_difference_cents"] if totals["verified_lines"] else None,
                       unresolved_requests=sum(r["status"] != "resolved" for r in record["requests"]),
                       renewed_review=bool(totals["superseded"] and not totals["verified_lines"])).model_dump(exclude=set() if fields else {"paired"})
    except (ValueError, KeyError, TypeError):
        raise IntegrityFailure("Unsafe leadership projection") from None


def _digest(record, summary):
    return canonical_id("97530_export_v1", dict(record=record,summary=summary))


def ensure_owner(state, context):
    if context["case"]["assignee"] != context["person"].sub or reviews.blind(state,context):
        raise Forbidden("Only the unblinded current assignee can export")


def freeze(cur, state, context, now):
    ensure_owner(state,context)
    if not state.get("recommendation"):
        raise ValueError("Save a human recommendation first")
    case = context["case"]
    cur.execute("SELECT version, action, recorded_at FROM dive_revision WHERE case_id=%s ORDER BY version",
                (case["case_id"],))
    timeline = [r | dict(recorded_at=r["recorded_at"].isoformat()) for r in cur.fetchall()]
    record = {key:state[key] for key in ("approved_on","milestones","questions","requests","recommendation")}
    record.update(contract_version=1, draft=True, version=case["version"], timeline=timeline,
                  source=context["proof"], reviews=reviews.project(state,context),
                  followup=followup(state,now), **context["analysis"])
    if state.get("related"):
        record["paired"] = comparison.project(context["comparison"], state, context, now)["brief"]
    summary = redact(record)
    cur.execute("""INSERT INTO dive_export(case_id,version,created_at,digest,record,summary)
                   VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT (case_id,version) DO NOTHING""",
                (case["case_id"],case["version"],now,_digest(record,summary),Jsonb(record),Jsonb(summary)))


def project(cur, state, context, now):
    ensure_owner(state,context)
    cur.execute("SELECT digest,version,created_at,summary FROM dive_export WHERE case_id=%s ORDER BY version DESC",
                (context["case"]["case_id"],))
    snapshots = [dict(digest=r["digest"], version=r["version"], created_at=r["created_at"].isoformat(),
                      summary=Summary.model_validate(r["summary"]).model_dump(exclude_unset=True)) for r in cur.fetchall()]
    return dict(exports=snapshots, recommendation=state.get("recommendation"), followup=followup(state, now))


def download(cur, state, context, digest, kind):
    ensure_owner(state,context)
    if kind not in {"record","summary"}:
        raise NotFound("Unknown export")
    cur.execute("SELECT * FROM dive_export WHERE case_id=%s AND digest=%s",(context["case"]["case_id"],digest))
    row = cur.fetchone()
    if not row:
        raise NotFound("Unknown export")
    registry.require_scopes(context["person"], row["record"]["requests"])
    if _digest(row["record"],row["summary"]) != digest or redact(row["record"]) != row["summary"]:
        raise IntegrityFailure("Invalid export")
    return dict(artifact=row[kind])
