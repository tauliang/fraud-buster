"""A masked view of authorized case versions. No public download of source locators."""

from uuid import uuid4
from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from fraud_buster.api.catalog import NotFound
from fraud_buster.api.record_routes import bounded_json
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.service import get_case
from fraud_buster.cases.worklist import list_cases
from . import adjudication, drafts, packet


class Version(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    expected_version: int = Field(ge=1)


class Edit(Version):
    route: str = Field(max_length=64)


def summary(body):
    return {
        k: body[k]
        for k in (
            "tag",
            "question",
            "roles",
            "listing",
            "views",
            "filters",
            "as_of",
            "sources",
            "gaps",
            "payment",
            "positive",
            "zero",
            "preliminary",
            "preliminary_from",
            "policy",
            "screen",
        )
    }


def detail(db, actor, cid, settings, *, download=False):
    with db.transaction():
        case = get_case(db, cid, actor, lock=True)
        body = packet.read(db, actor, cid)
        pin = case["oig_refs"][-1]
        versions = [
            dict(
                edition=idx + 1,
                as_of=item["as_of"],
                views=item["views"],
                question=item["question"]["title"],
            )
            for idx in range(len(case["oig_refs"]))
            for item in [packet.read(db, actor, cid, idx)]
        ]
        result = summary(body) | dict(
            classification=pin["classification"],
            state=case["state"],
            version=case["version"],
            checks=body["checks"],
            codes=pin["codes"],
            months=pin["months"],
            versions=versions,
            assumption="A published line is not a visit. An identifier match cannot prove eligibility, intent or settlement.",
        )
        if download:
            if case.get("oig_receipt"):
                adjudication.history(db, cid, actor, settings=settings)
            return result
        plan = body["evidence"].get("requests")
        draft = drafts.current(db, actor, cid)
        proposal = None
        if draft:
            proposal = {
                k: draft[k]
                for k in ("period", "questions", "gaps", "status", "purpose", "sent")
            }
            proposal.update(
                selected=plan["selected"],
                sample=[
                    {k: r[k] for k in ("month", "code", "reasons")}
                    for r in plan["locators"]
                ],
            )
        evidence = {k: v for k, v in body["evidence"].items() if k != "requests"}
        admin = evidence.get("administrative") or {}
        for item in admin.get("intervals", []):
            item["supporting_rows"] = len(item.pop("references", []))
        assigned = case["assignee"] == actor["sub"]
        eligible = []
        history = []
        if case.get("oig_receipt"):
            history = adjudication.history(db, cid, actor, settings=settings)["items"]
        if assigned and settings.get("person_authority"):
            eligible = adjudication.approved(db, cid, actor, settings=settings)
        routes = (
            sorted(settings.get("oig_routes", {})) if assigned and not history else []
        )
        return result | dict(
            case_id=cid,
            assigned=assigned,
            unassigned=not case["assignee"],
            draft=proposal,
            evidence=evidence,
            routes=routes,
            receipts=eligible,
            history=history,
        )


def register(app, auth, secret):
    settings = app.state.settings

    def reply(request, **data):
        return JSONResponse(
            dict(contract_version=1, request_id=request.state.request_id, **data),
            headers={"Cache-Control": "no-store"},
        )

    def can_replay(person):
        return bool(
            settings.get("auth_mode") == "local"
            and settings.get("oig_local_demo")
            and callable(settings.get("oig_redeliver"))
            and "administrator" in person.roles
        )

    @app.get("/v1/oig")
    def queue(request: Request, cursor: str | None = None):
        person = auth(request)
        actor = person.model_dump()
        db = request.state.connection
        page = list_cases(
            db,
            actor,
            dict(origin="oig"),
            limit=100,
            secret=secret,
            settings=settings,
            cursor=cursor,
        )
        items = []
        for row in page["items"]:
            cid = row["case_id"]
            body = packet.read(db, actor, cid)
            items.append(
                summary(body)
                | dict(
                    case_id=cid,
                    state=row["state"],
                    priority=row["priority"],
                    assigned=bool(row["assignee"]),
                    classification=row["oig_summary"]["classification"],
                )
            )
        items.sort(
            key=lambda r: (
                {"urgent": 0, "high": 1, "normal": 2, "low": 3}[r["priority"]],
                r["question"]["rank"],
                r["tag"],
            )
        )
        return reply(
            request,
            items=items,
            can_replay=can_replay(person),
            next_cursor=page["next_cursor"],
        )

    @app.post("/v1/oig/replay")
    def replay(request: Request):
        person = auth(request)
        if not can_replay(person):
            raise NotFound("Entity is unavailable")
        outcome = settings["oig_redeliver"](
            request.state.connection, person.model_dump()
        )["outcomes"]
        return reply(
            request, reused=outcome.get("reused", 0), created=outcome.get("created", 0)
        )

    @app.get("/v1/oig/{cid}")
    def show(cid: str, request: Request):
        return reply(
            request,
            **detail(
                request.state.connection, auth(request).model_dump(), cid, settings
            ),
        )

    @app.get("/v1/oig/{cid}/summary")
    def export(cid: str, request: Request):
        data = detail(
            request.state.connection,
            auth(request).model_dump(),
            cid,
            settings,
            download=True,
        )
        return JSONResponse(
            data,
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'attachment; filename="oig-review.json"',
            },
        )

    @app.post("/v1/oig/{cid}/claim")
    async def claim(cid: str, request: Request):
        actor = auth(request).model_dump()
        db = request.state.connection
        body = Version.model_validate(await bounded_json(request))
        case = get_case(db, cid, actor)
        if not case.get("oig_refs"):
            raise NotFound("Entity is unavailable")
        updated = apply_command(
            db,
            cid,
            actor,
            dict(
                type="claim",
                command_id=str(uuid4()),
                reason="Take ownership of OIG evidence gaps",
                expected_version=body.expected_version,
                parameters={},
                evidence_refs=[case["oig_refs"][-1]["bundle_id"]],
            ),
            settings=settings,
        )
        return reply(request, version=updated["version"])

    @app.post("/v1/oig/{cid}/draft")
    async def edit(cid: str, request: Request):
        actor = auth(request).model_dump()
        data = Edit.model_validate(await bounded_json(request))
        updated = drafts.revise(
            request.state.connection,
            actor,
            cid,
            data.expected_version,
            data.route,
            settings,
        )
        return reply(request, version=updated["version"])

    @app.post("/v1/oig/{cid}/receive")
    async def receive(cid: str, request: Request):
        actor = auth(request).model_dump()
        outcome = adjudication.receive(
            request.state.connection,
            cid,
            actor,
            await bounded_json(request),
            settings=settings,
        )
        return reply(request, version=outcome["version"])
