"""Authorized views over a pinned 97530 case. Never accept dossier contents from a client."""
from fastapi import Request
from fastapi.responses import JSONResponse

from fraud_scout.api.catalog import NotFound
from fraud_scout.cases.service import get_case, review_role
from fraud_scout.deep_dive.source import is_episode, exhibit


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
        person = auth(request)
        review_role(person)
        case = get_case(request.state.connection, case_id, person.model_dump())
        return response(request, version=case["version"], source=exhibit(origin(case)))
