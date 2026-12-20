"""A per-case lock protects the current investigation and all of its prior snapshots."""
from datetime import datetime, UTC
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_scout.cases.independent import invalidate_round
from fraud_scout.cases.service import event, get_case, review_role
from fraud_scout.contracts.errors import Forbidden, StaleVersion
from fraud_scout.deep_dive import questions, source


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=1)
    action: str
    parameters: dict


def apply(state, command, now, context):
    try:
        questions.change(state, command.action, command.parameters, now.date(), context["citations"])
    except (KeyError, TypeError):
        raise ValueError("Invalid investigation command") from None


def projection(state, context):
    return dict(investigation=state, choices=context["citations"])


def operate(connection, case_id, person, settings, command=None):
    from fraud_scout.deep_dive.routes import origin

    review_role(person)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        case = get_case(connection, case_id, person.model_dump(), lock=True)
        bundle = origin(case)
        proof = source.exhibit(bundle)
        cur.execute("SELECT payload FROM dive_revision WHERE case_id=%s ORDER BY version DESC LIMIT 1", (case_id,))
        row = cur.fetchone()
        state = row["payload"] if row else questions.initial(case["assignee"])
        now = datetime.now(UTC)
        editable = case["assignee"] == person.sub and case["state"] != "closed"
        context = dict(citations={k:[] for k in questions.QUESTIONS}, case=case, person=person,
                       settings=settings, proof=proof)
        if command:
            if not editable:
                raise Forbidden("Only the current assignee can edit")
            if command.version != case["version"]:
                raise StaleVersion("Reload this investigation")
            apply(state, command, now, context)
            cur.execute("INSERT INTO dive_revision(case_id,version,actor,action,payload) VALUES(%s,%s,%s,%s,%s)",
                        (case_id, case["version"]+1, person.sub, command.action, Jsonb(state)))
            invalidate_round(cur, case)
            cur.execute("UPDATE review_approval SET valid=false WHERE case_id=%s AND valid", (case_id,))
            if case["state"] == "ready_for_external_review":
                case["state"] = "in_review"
            case.update(deep_summary=questions.summary(state), version=case["version"]+1,
                        readiness=None, approval_basis_hash=None)
            event(cur, case, person.sub, dict(command_id=str(uuid4()),type="investigation",
                  evidence_refs=[bundle["bundle_id"]], parameters={},
                  reason=" · ".join([command.action, *[k+" "+q["status"] for k,q in case["deep_summary"].items()]])), command.version)
        cur.execute("INSERT INTO dive_access(case_id,version,actor,operation) VALUES(%s,%s,%s,%s)",
                    (case_id,case["version"],person.sub,command.action if command else "read"))
        return dict(version=case["version"], source=proof, editable=editable, today=now.date().isoformat(),
                    **projection(state, context))
