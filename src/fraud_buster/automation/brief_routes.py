"""Explicit internal review of a cited draft. Never dispatch a request or approve a case."""
from typing import Literal

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.auth import principal
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.automation.brief import project
from fraud_buster.automation.preparation import latest
from fraud_buster.cases.independent import require_qualification, standalone
from fraud_buster.cases.service import get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion


class Review(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    brief_id: str = Field(pattern=r'^[a-f0-9]{64}$')
    action: Literal['attest', 'reject']
    choice: Literal['template','records','scope']
    active_seconds: int = Field(ge=0, le=86400)


def record(connection, case_id, actor, settings, body):
    person = principal(actor)
    review_role(person)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        case = get_case(connection, case_id, actor, lock=True)
        if case['assignee'] != person.sub or case['state'] != 'in_review':
            raise Forbidden('An assigned investigator must review the draft')
        if standalone(case):
            require_qualification(connection, case, actor, settings)
        current = latest(connection, case['case_id'], actor, settings)
        draft = project(current.get('brief'), blinded=False) if current else None
        if not draft or draft['brief_id'] != body.brief_id or case['version'] != current['version']:
            raise StaleVersion('Refresh the current evidence first')
        key = (case['case_id'], current['digest'], person.sub)
        result = body.model_dump() | dict(template=draft['template'], corrections=int(body.choice != 'template'),
                                           next_step=draft['choices'][body.choice] if body.action=='attest' else None)
        cur.execute('SELECT payload FROM automation_brief_review WHERE case_id=%s AND digest=%s AND actor=%s', key)
        existing = cur.fetchone()
        if existing:
            if existing['payload'] != result:
                raise IdempotencyConflict('A review is already recorded for this draft')
        else:
            cur.execute('INSERT INTO automation_brief_review (case_id,digest,actor,payload) VALUES(%s,%s,%s,%s)',
                        (*key, Jsonb(result)))
        return result


def register_briefs(app, auth):
    @app.post('/v1/cases/{case_id}/automation/brief')
    async def review(case_id: str, request: Request):
        who = auth(request).model_dump()
        body = Review.model_validate(await bounded_json(request,limit=2048))
        result = await run_in_threadpool(record,request.state.connection,case_id,who,app.state.settings,body)
        return JSONResponse(dict(contract_version=1,request_id=request.state.request_id,review=result),
                            headers={'Cache-Control':'no-store'})
