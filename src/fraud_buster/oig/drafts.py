"""A draft is an internal proposal. This module has no delivery channel."""

from uuid import uuid4
from psycopg.types.json import Jsonb
from fraud_buster.api.auth import principal
from fraud_buster.cases.service import event, get_case, review_role
from fraud_buster.contracts.errors import Forbidden, StaleVersion
from . import requests, release


def retain(connection, cid, body):
    if plan := body["evidence"].get("requests"):
        draft = plan["draft"]
        connection.execute(
            """insert into oig_draft(case_id,slot,body) values(%s,%s,%s)
            on conflict do nothing""",
            (cid, draft["slot"], Jsonb(draft)),
        )


def current(connection, actor, cid):
    from .packet import read

    plan = read(connection, actor, cid)["evidence"].get("requests")
    if not plan:
        return None
    return connection.execute(
        "select body from oig_draft where case_id=%s and slot=%s",
        (cid, plan["draft"]["slot"]),
    ).fetchone()[0]


def revise(connection, actor, cid, version, route, settings):
    """Only server-approved sets of routing references may be attached."""
    person = principal(actor)
    review_role(person)
    with connection.transaction(), connection.cursor() as cur:
        case = get_case(connection, cid, actor, lock=True)
        if (
            case["assignee"] != person.sub
            or case["state"] not in {"open", "triaged", "in_review"}
            or case["readiness"]
            or case.get("oig_receipt")
        ):
            raise Forbidden("The assigned investigator must review this draft")
        if case["version"] != version:
            raise StaleVersion("Case version has changed")
        existing = current(connection, actor, cid)
        preset = settings.get("oig_routes", {}).get(route)
        if not existing or not preset:
            raise ValueError("Routing unavailable")
        update = requests.revise(existing, preset)
        if update == existing:
            return case
        cur.execute(
            "update oig_draft set body=%s where case_id=%s and slot=%s",
            (Jsonb(update), cid, existing["slot"]),
        )
        body = dict(
            command_id=str(uuid4()),
            type="revise_oig_draft",
            reason="Updated unsent records proposal",
            evidence_refs=[case["oig_refs"][-1]["bundle_id"]],
            parameters=dict(revision=release.identity(update)),
        )
        return event(cur, case | dict(version=version + 1), person.sub, body, version)
