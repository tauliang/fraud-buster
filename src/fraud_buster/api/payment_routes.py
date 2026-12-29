"""Private, no-store investigator traces and versioned decisions."""
from datetime import UTC, datetime
from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from psycopg.rows import dict_row
from pydantic import Field

from fraud_buster.api.record_routes import bounded_json
from fraud_buster.automation.payments import Finding, protected_context, reconcile
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden
from fraud_buster.deep_dive import registry
from fraud_buster.deep_dive.routes import response
from fraud_buster.deep_dive.workspace import Command, operate


class Edit(Finding):
    version: int = Field(ge=1)


def _read(conn, case_id, person, settings, edit=None):
    with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        case = get_case(conn, case_id, person.model_dump(), lock=True)
        command = Command(version=edit.version, action="payment_disposition",
                          parameters=edit.model_dump(exclude={"version"})) if edit else None
        view = operate(conn, case_id, person, settings, command)
        if view["restricted"]:
            raise Forbidden("An active assignment is required")
        cur.execute("SELECT payload FROM dive_revision WHERE case_id=%s ORDER BY version DESC LIMIT 1",
                    (case_id,))
        row = cur.fetchone()
        state = row["payload"] if row else dict(requests=[])
        now = settings.get("dive_clock", lambda: datetime.now(UTC))()
        classification = view["source"]["classification"]
        catalog = registry.approved(settings, person, case_id, classification, now)
        ctx = protected_context(case, person, classification, now, state, catalog)
        return dict(version=view["version"], editable=view["editable"], payments=reconcile(ctx))


def register_payments(app, auth):
    @app.get("/v1/cases/{case_id}/payments")
    def read(case_id: str, request: Request):
        result = _read(request.state.connection, case_id, auth(request), app.state.settings)
        return response(request, **result)

    @app.post("/v1/cases/{case_id}/payments")
    async def update(case_id: str, request: Request):
        person = auth(request)
        edit = Edit.model_validate(await bounded_json(request, limit=4096))
        result = await run_in_threadpool(_read, request.state.connection, case_id,
                                         person, app.state.settings, edit)
        return response(request, **result)
