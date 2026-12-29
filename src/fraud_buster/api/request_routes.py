"""Save an existing server-side proposal as a draft. No outreach endpoint."""
from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.auth import principal
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.automation.requests import ordinary_fields
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.service import get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion
from fraud_buster.deep_dive.workspace import Command, operate


class Accept(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    request_id: str = Field(pattern=r"^[a-f0-9]{64}$")


def _latest(conn, case_id, actor, settings):
    from fraud_buster.automation.preparation import latest
    return latest(conn, case_id, actor, settings)


def save(conn, case_id, actor, settings, identity):
    person = principal(actor)
    review_role(person)
    with conn.transaction():
        case = get_case(conn, case_id, actor, lock=True)
        if case["assignee"] != person.sub or case["state"] == "closed":
            raise Forbidden("A current assignment is required")
        data = _latest(conn, case_id, actor, settings)
        if not data or case["version"] != data["version"]:
            raise StaleVersion("Refresh the investigation")
        draft = next((d for d in data["requests"] if d["request_id"] == identity), None)
        if not draft or not draft["usable"] or draft["status"] != "draft" or draft["native_id"]:
            raise IdempotencyConflict("Resolve the draft exceptions or use the existing request")
        if draft["channel"] == "restricted":
            fields = {k:draft[k] for k in ("question_id", "custodian", "owner", "access_basis", "due_date")}
            result = operate(conn, case_id, person, settings, Command(
                action="request", version=case["version"], parameters=fields | dict(status="draft")))
        else:
            command = dict(type="create_evidence_request", command_id="draft-"+identity,
                           reason="Save a reviewed, unsent records request", expected_version=case["version"],
                           parameters=ordinary_fields(draft))
            result = apply_command(conn, case_id, actor, command, settings=settings)
        return dict(version=result["version"], status="draft")


def register_requests(app, auth):
    @app.post("/v1/cases/{case_id}/automation/requests")
    async def accept(case_id: str, request: Request):
        actor = auth(request).model_dump()
        body = Accept.model_validate(await bounded_json(request, limit=1024))
        result = await run_in_threadpool(save, request.state.connection, case_id, actor,
                                         app.state.settings, body.request_id)
        return JSONResponse(dict(contract_version=1, request_id=request.state.request_id, **result),
                            headers={"Cache-Control": "no-store"})
