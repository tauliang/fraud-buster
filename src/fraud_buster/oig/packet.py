"""Deterministic case preparation over authorized historical evidence."""

import json
from collections import Counter
from pathlib import Path

from psycopg.types.json import Jsonb

from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import NotFound
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from . import (
    administrative,
    continuity,
    dental,
    drafts,
    requests,
    homecare,
    network,
    origin,
    release,
    screen,
)

CHECKS = dict(
    administrative=administrative.run,
    dental=dental.run,
    homecare=homecare.run,
    continuity=continuity.run,
    network=network.run,
    requests=requests.run,
)
SKIP = dict(dental="No eligible dental activity", homecare="No listed T1019 biller")
VIEWS = {
    "all": "Complete months only",
    "positive": "Positive published totals before the preliminary period",
    "narrow": "Also require the listed biller, skip the first three full months and require 20 beneficiaries per cell",
}


def grants(cohort):
    return [
        dict(dataset=source, program="Medicaid", provider_role=role, cohort=cohort)
        for source, roles in {
            "hcpcs": ["billing", "servicing"],
            "ndc": ["billing", "prescribing"],
            "oig": ["listed"],
            "enrollment": ["enrolled"],
            "revoked": ["context"],
        }.items()
        for role in roles
    ]


def question(evidence):
    """Order by the question a reviewer can test. No provider or alias lookup."""
    dental_check = evidence.get("dental") or {}
    care = evidence.get("homecare") or {}
    admin = evidence.get("administrative") or {}
    history = evidence.get("continuity") or {}
    if any(panel["doubles"] for panel in dental_check.get("episodes", [])):
        result = (
            1,
            "Repeated dental line counts",
            "Exact doubles recur across procedure cells.",
            "A smaller panel and a same-rate comparison support a reporting explanation. A ratio cannot identify individual services.",
            "Trace original lines through export joins, adjustments and settlement.",
        )
    elif care.get("exclusive_months"):
        result = (
            2,
            "Billing account eligibility",
            "Published billing overlaps exclusion status 72.",
            "Administrative updates may reflect one event. Current mapping can misattribute a historical account.",
            "Confirm the final release, state account, waiver scope, visit and remittance.",
        )
    elif history.get("transport"):
        result = (
            3,
            "Transport activity",
            "The listed party appears in both transport roles.",
            "Broker changes, closure or suppression can explain an apparent exit.",
            "Reconcile dispatch logs, authorizations and broker accounts.",
        )
    elif admin.get("license_conflict_months"):
        result = (
            4,
            "Ongoing billing attribution",
            "Service months overlap an individual credential conflict.",
            "Active facility or encounter records can describe a different role.",
            "Verify dated credentials, facility assignment and actual service provider.",
        )
    elif admin.get("medicare_matches"):
        result = (
            5,
            "Program and effective dates",
            "A Medicare record shares the identifier.",
            "A Medicare bar cannot determine Medicaid eligibility.",
            "Reconcile effective dates and payer-specific exceptions.",
        )
    else:
        result = (
            5,
            "Provider role and timing",
            "Published activity overlaps a full exclusion month.",
            "Suppression, corrections or an account change could explain the overlap.",
            "Verify identity, actual service role and payer records.",
        )
    return dict(zip(("rank", "title", "support", "alternative", "next"), result))


def load(root, name):
    return json.loads((root / name / "result.json").read_text())


def evaluate(operation):
    def check(ctx, db, work):
        screen.history(ctx, db)
        try:
            return dict(status="completed", items=operation(db))
        except (TimeoutError, PermissionError, FileNotFoundError, ValueError) as exc:
            reason = {
                TimeoutError: "timed_out",
                PermissionError: "denied",
                FileNotFoundError: "missing",
                ValueError: "conflicted",
            }
            return dict(status=reason[type(exc)], items={})

    return check


def summarize(rows, preliminary):
    positive = [
        r
        for r in rows
        if r["amt"] is not None and r["amt"] > 0 and r["mo"] < preliminary
    ]
    narrow = [
        r
        for r in positive
        if r["role"] != "servicing" and r["u"] >= 20 and r["elapsed"] > 3
    ]
    return {
        k: dict(rows=len(v), lines=sum(r["n"] for r in v))
        for k, v in zip(VIEWS, (rows, positive, narrow))
    }


def assemble(ctx, db, work):
    screen.history(ctx, db)
    root = ctx["root"]
    cat = ctx["catalog"]
    results = {k: load(root, k) for k in CHECKS}
    sources = {
        k: {field: e[field] for field in ("known_at", "sha256", "rows")}
        for k, e in cat["sources"].items()
    }
    packets = {}
    for tag, subject, start, end, ambiguous in db.sql(
        "select tag,id,event_date,until_date,ambiguous from leads order by tag"
    ).fetchall():
        rows = (
            db.execute(
                """select ord,mo,c,role,u,n,amt,usable_secondary,
            lag_m+if(day(event_date)=1,1,0) elapsed from h where tag=? and period='after' and flag='selected'
            order by ord""",
                [tag],
            )
            .to_arrow_table()
            .to_pylist()
        )
        roles = sorted(
            {
                item
                for r in rows
                for item in (
                    ["billing", "servicing"] if r["role"] == "both" else [r["role"]]
                )
            }
        )
        checks = {}
        evidence = {}
        for k, result in results.items():
            exhibit = result["items"].get(tag)
            status = result["status"]
            if exhibit is None and status == "completed":
                status = "not_applicable" if k in SKIP else "missing"
            checks[k] = dict(
                status=status,
                reason=SKIP[k] if status == "not_applicable" else status,
                digest=release.identity(exhibit),
            )
            evidence[k] = exhibit
        prelim = cat["preliminary_from"][:7]
        body = dict(
            tag=tag,
            policy="oig-review-v1",
            question=question(evidence),
            roles=roles,
            listing=str(start),
            as_of=cat["as_of"],
            sources=sources,
            checks=checks,
            evidence=evidence,
            views=summarize(rows, prelim),
            filters=VIEWS,
            zero=sum(r["amt"] == 0 for r in rows),
            positive=sum(r["amt"] is not None and r["amt"] > 0 for r in rows),
            preliminary=sum(r["n"] for r in rows if r["mo"] >= prelim),
            preliminary_from=prelim,
            screen=load(root, "screen"),
            payment="unknown",
            gaps=[
                "Dated identity and waiver scope",
                "Original service records",
                "Final payer ledger",
            ]
            + [
                k + " · " + c["status"]
                for k, c in checks.items()
                if c["status"] not in {"completed", "not_applicable"}
            ],
        )
        episode = dict(
            tag=tag,
            subject_key=release.identity(["listed", subject]),
            start=str(start),
            end=str(end) if end else None,
            roles=roles,
            months=sorted({r["mo"] for r in rows}),
            codes=sorted({r["c"] for r in rows}),
            unknown_servicer=any(not r["usable_secondary"] for r in rows),
            ambiguous=ambiguous,
            evidence_refs=[release.identity(body)],
        )
        packets[tag] = dict(episode=episode, packet=body)
    return packets


def read(connection, actor, case_id, index=-1):
    case = get_case(connection, case_id, actor)
    if not case.get("oig_refs"):
        raise NotFound("Entity is unavailable")
    pin = case["oig_refs"][index]
    row = connection.execute(
        "select body from oig_packet where case_id=%s and pin=%s",
        (case_id, pin["bundle_id"]),
    ).fetchone()
    if not row or release.identity(row[0]) not in pin["evidence_refs"]:
        raise IntegrityFailure("Case evidence unavailable")
    return row[0]


def publish(connection, actor, settings, run_id, results):
    params = dict(
        scopes=grants(settings["cohort"]),
        release_family="medicaid-oig",
        run_id=run_id,
        classification=settings.get("classification", "historical"),
    )
    outcomes = []
    with connection.transaction():
        for tag, item in sorted(results.items()):
            if release.identity(item["packet"]) not in item["episode"]["evidence_refs"]:
                raise IntegrityFailure("Packet digest mismatch")
            [result] = origin.dispatch(
                connection,
                actor,
                episodes=[item["episode"]],
                settings=settings,
                **params,
            )
            outcomes.append(result)
            if not result["case_id"]:
                continue
            connection.execute(
                """insert into oig_packet(case_id,pin,body) values(%s,%s,%s)
                on conflict do nothing""",
                (result["case_id"], result["pin"], Jsonb(item["packet"])),
            )
            drafts.retain(connection, result["case_id"], item["packet"])
    return outcomes


def stages():
    return {
        "screen": screen.compute,
        **{k: evaluate(v) for k, v in CHECKS.items()},
        "packets": assemble,
    }


def prepare(connection, actor, settings):
    person = principal(actor)
    try:
        for grant in grants(settings["cohort"]):
            person.require_scope(grant)
    except Forbidden:
        return dict(status="blocked", stage="authorization", reason="denied")
    response = release.run(settings, stages())
    if response["status"] == "complete":
        root = Path(settings["output_root"]) / response["run_id"]
        results = load(root, "packets")
        outcomes = publish(connection, actor, settings, response["run_id"], results)
        response["outcomes"] = dict(Counter(r["action"] for r in outcomes))
        if response["outcomes"].get("exception"):
            response["status"] = "partial"
    return response
