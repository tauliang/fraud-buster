"""Exercise the production HTTP boundary against a disposable registry."""
import json

from fraud_buster.deep_dive.source import SCOPE
from deep_fixtures.registry import reference


def publish(env, *records):
    path = env["app"].state.settings["deep_dive_file"]
    path.write_text(json.dumps(dict(contract_version=1, records=[
        reference(env["id"], SCOPE, **r) for r in records
    ])))


def auth(env, sub, role="reviewer"):
    return {"Authorization": "Bearer " + env["token"](sub=sub, roles=[role], data_scopes=[SCOPE])}


def read(env, headers=None):
    response = env["client"].get(env["path"], headers=headers or {})
    assert response.status_code == 200, response.text
    return response.json()


def post(env, action, parameters, *, headers=None, status=200):
    version = read(env)["version"]
    response = env["client"].post(env["path"], headers=headers or {},
        json=dict(action=action, version=version, parameters=parameters))
    assert response.status_code == status, response.text
    return response.json()


def receive(env, kind, version="v1", **kwargs):
    catalog = read(env)["evidence"]["catalog"]
    item = next(r for r in catalog if r["source_type"] == kind and r["source_version"] == version)
    return post(env, "request", dict(question_id=item["question_id"], status="received",
                                    evidence_id=item["evidence_id"], access_basis="Simulation"), **kwargs)
