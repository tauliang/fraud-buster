"""Authorized views over a pinned 97530 case. Never accept dossier contents from a client."""
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from fraud_buster.api.catalog import NotFound
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.deep_dive.workspace import Command, operate
from fraud_buster.deep_dive.source import is_episode


def origin(case):
    bundles = [p["bundle"] for p in case.get("provider_refs", []) if is_episode(p["bundle"])]
    if len(bundles) != 1:
        raise NotFound("A single 97530 dossier is required")
    return bundles[0]


def response(request, **values):
    return JSONResponse(dict(contract_version=1, request_id=request.state.request_id, **values),
                        headers={"Cache-Control": "no-store"})


def register_deep_dive(app, auth):
    @app.get("/v1/cases/{case_id}/deep-dive")
    def read(case_id: str, request: Request):
        return response(request, **operate(request.state.connection, case_id, auth(request), app.state.settings))

    @app.get("/v1/cases/{case_id}/deep-dive/exports/{digest}/{kind}")
    def download(case_id: str, digest: str, kind: str, request: Request):
        result = operate(request.state.connection, case_id, auth(request), app.state.settings,
                         download=(digest,kind))
        return response(request, **result)

    @app.post("/v1/cases/{case_id}/deep-dive")
    async def update(case_id: str, request: Request):
        person = auth(request)
        command = Command.model_validate(await bounded_json(request))
        result = await run_in_threadpool(operate, request.state.connection, case_id, person, app.state.settings, command)
        return response(request, **result)
