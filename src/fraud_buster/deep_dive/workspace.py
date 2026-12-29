"""A per-case lock protects the current investigation and all of its prior snapshots."""
from datetime import datetime, UTC
from uuid import uuid4

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.cases.independent import invalidate_round, resolve_person
from fraud_buster.cases.service import event, get_case, review_role
from fraud_buster.contracts.errors import Forbidden, StaleVersion
from fraud_buster.deep_dive import questions, source, registry, handoffs, payments, volume, clinical, reviews, reports, comparison


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    version: int = Field(ge=1)
    action: str
    parameters: dict


def prepare(state, context):
    catalog = context["catalog"]
    active, citations = {}, {}
    for request in state["requests"]:
        key = request["question_id"]
        citations[key] = []
        if any(item["evidence_id"] not in catalog for item in request["history"]):
            raise Forbidden("Evidence approval unavailable")
        if request["conflict"]:
            continue
        for entry in registry.current_history(request):
            ref = catalog[entry["evidence_id"]]
            if ref.source_type != "audit" and ref.source_type in active:
                raise ValueError("Link one consolidated edition per source type")
            active[ref.source_type] = ref
            citations[key].append(dict(value=entry["evidence_id"], label=ref.source_type+" · "+ref.version))
    analysis = {"handoffs": None}
    if "handoff" in active:
        ref = active["handoff"]
        for request in state["requests"]:
            for entry in request["history"]:
                if entry["finding_id"] == ref.finding_id and entry["source_type"] == "handoff":
                    key = entry["evidence_id"]
                    analysis["handoffs"] = handoffs.trace_handoffs(
                        catalog[key].payload, key, analysis["handoffs"])
    ledger = payments.reconcile(active["claims"].payload) if "claims" in active else None
    if ledger and context["proof"]["classification"] == "historical":
        for month, source_month in zip(ledger["months"], context["proof"]["months"], strict=True):
            if month["published_lines"] not in (None, source_month["released_lines"]):
                raise ValueError("Use the published counts for this episode")
    analysis["payments"] = ledger
    growth = active.get("growth")
    analysis["volume"] = None
    if ledger and growth and growth.payload.get("claims_version") == ledger["source_version"]:
        analysis["volume"] = volume.analyze(active["claims"].payload, growth.payload)
    analysis["clinical"] = None
    if analysis["volume"]:
        draw = state.get("sample")
        outcomes = state.get("outcomes", [])
        analysis["clinical"] = dict(sample=draw, outcomes=outcomes,
                                    summary=clinical.summarize(draw, outcomes) if draw else None)
    context.update(active=active, citations=citations, analysis=analysis)


def examine(state, command, now, context):
    active = context["active"]
    params = command.parameters
    if not context["analysis"]["volume"]:
        raise ValueError("Reconcile the payment and growth evidence first")
    batch = active["claims"].payload
    if command.action == "sample":
        if state.get("sample") or set(params) != {"seed","per_month","high_units"}:
            raise ValueError("Use a new source edition to repeat a frozen draw")
        plan = dict(**params, contract_version=1, sampled_on=now.date().isoformat())
        state.update(sample=clinical.sample(batch, active["growth"].payload, plan), outcomes=[])
    else:
        key = params["line_id"]
        notes = active["notes"]
        record = notes.payload["records"][key]
        if (set(params) != {"line_id"} or record["line_id"] != key
                or record["source_version"] != notes.version or record["source_record"] != notes.source_record
                or any(row["line_id"] == key for row in state["outcomes"])):
            raise ValueError("Use an unexamined service and matching clinical edition")
        state["outcomes"].append(clinical.assess(batch, state["sample"], record))
    prepare(state, context)


def apply(state, command, now, context):
    try:
        if command.action == "payment_disposition":
            from fraud_buster.automation.payments import record
            record(state, command.parameters, now, context)
            reviews.invalidate(state, now)
        elif command.action == "link_pair":
            if not comparison.link(state, context["comparison"], command.parameters):
                return False
            reviews.invalidate(state, now)
        elif command.action == "recommend":
            reports.recommend(state,command.parameters,context)
        elif command.action.startswith("review_"):
            reviews.change(state, command.action, command.parameters, now, context)
            if command.action == "review_decision":
                key = command.parameters["question_id"]
                decision = state["decisions"][key]
                status = {"reporting_defect":"data_defect", "supported_service":"explained",
                          "missing_evidence":"blocked"}.get(decision["outcome"], "concern")
                state["questions"][key].update(status=status, **{
                    k:decision[k] for k in ("citation","contrary","rationale")})
        elif command.action in {"sample","assess"}:
            examine(state, command, now, context)
        elif command.action == "request":
            requests = registry.update_request(state["requests"], command.parameters, context["catalog"], now)
            if requests == state["requests"] and command.parameters["status"] == "received":
                return False
            state["requests"] = requests
            if command.parameters["status"] == "received":
                source_type = context["catalog"][command.parameters["evidence_id"]].source_type
                reviews.invalidate(state, now, question=command.parameters["question_id"], source=source_type)
                q = state["questions"][command.parameters["question_id"]]
                if q["citation"]:
                    q.update(status="contested", citation=None)
                if source_type in {"claims","growth"}:
                    state.pop("sample",None)
                    state.pop("outcomes",None)
                if source_type == "notes" and state.get("outcomes"):
                    state["outcomes"] = []
                prepare(state, context)
        else:
            values = {key: [option["value"] for option in options]
                      for key, options in context["citations"].items()}
            questions.change(state, command.action, command.parameters, now.date(), values)
            if command.action == "question":
                state.get("decisions",{}).pop(command.parameters["question_id"],None)
        if command.action != "recommend":
            state.pop("recommendation", None)
        return True
    except (KeyError, TypeError):
        raise ValueError("Invalid investigation command") from None


def projection(state, context):
    view = reviews.project(state, context)
    if reviews.blind(state, context) or context["person"].sub != context["case"]["assignee"]:
        return dict(restricted=True, reviews=view, investigation=None,
                    choices=dict(identifiers=[], volume=[]), evidence=dict(requests=[], catalog=[]),
                    **dict.fromkeys(context["analysis"]))
    seen = {(e["finding_id"], e["version"]) for r in state["requests"] for e in r["history"]}
    catalog = [dict(evidence_id=key, question_id=r.question_id, source_type=r.source_type,
                    source_version=r.version, available_at=r.available_at)
               for key,r in context["catalog"].items()
               if not r.supersedes or (r.finding_id, r.supersedes) in seen]
    return dict(restricted=False, reviews=view, **context["analysis"], investigation={k:state[k] for k in ("approved_on","milestones","questions")},
                evidence=dict(requests=state["requests"], catalog=catalog), choices=context["citations"])


def operate(connection, case_id, person, settings, command=None, *, download=None, closing=False):
    from fraud_buster.deep_dive.routes import origin

    review_role(person)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        case = get_case(connection, case_id, person.model_dump(), lock=True)
        bundle = origin(case)
        proof = source.exhibit(bundle)
        cur.execute("SELECT payload FROM dive_revision WHERE case_id=%s ORDER BY version DESC LIMIT 1", (case_id,))
        row = cur.fetchone()
        state = row["payload"] if row else questions.initial(case["assignee"])
        now = settings.get("dive_clock", lambda: datetime.now(UTC))()
        state.setdefault("requests", registry.draft_requests(case["assignee"]))
        registry.require_scopes(person, state["requests"])
        from fraud_buster.automation.routing import eligible, policy
        if policy(settings):
            eligible(settings,case,state,person.sub,reviewer=bool(command and command.action in
                     {'review_vote','review_adjudicate'}))
        if command and command.action=='review_start' and policy(settings):
            from fraud_buster.automation.routing import check_reviewers
            selection = reviews.Start.model_validate(command.parameters)
            check_reviewers(cur,settings,case,selection.reviewers)
        editable = case["assignee"] == person.sub and case["state"] != "closed"
        context = dict(identity=resolve_person(settings,person.sub), case=case, person=person,
                       settings=settings, proof=proof)
        if case["assignee"] != person.sub and not reviews.authorized(state, context):
            raise Forbidden("An active assignment is required")
        context["catalog"] = registry.approved(settings, person, case_id, proof["classification"], now)
        prepare(state, context)
        context["comparison"] = comparison.load(cur, bundle, state)
        previous = context["comparison"]
        superseded = bool(previous and previous["digest"] != previous["latest"])
        if closing:
            return not superseded and reviews.ready(state, context)
        if download:
            result = reports.download(cur, state, context, *download)
            cur.execute("INSERT INTO dive_access(case_id,version,actor,operation) VALUES(%s,%s,%s,%s)",
                        (case_id,case["version"],person.sub,"download_"+download[1]))
            return result
        if command:
            if (not editable or reviews.blind(state, context)) and command.action not in {
                    "review_vote","review_adjudicate"}:
                raise Forbidden("Only the current assignee can edit")
            if command.version != case["version"]:
                raise StaleVersion("Reload this investigation")
        if command and superseded:
            if command.action != "refresh_pair" or command.parameters != {"latest":previous["latest"]}:
                raise StaleVersion("Review the newer comparison before continuing")
            state.pop("related")
            state.pop("recommendation", None)
            reviews.invalidate(state, now)
            context["comparison"] = comparison.load(cur, bundle, state)
        if command and command.action == "export":
            if command.parameters:
                raise ValueError("Export uses saved case data only")
            reports.freeze(cur, state, context, now)
        elif command and (superseded or apply(state, command, now, context)):
            if command.action=="request" and command.parameters.get("status")=="received":
                from fraud_buster.automation.reassessment import receipt
                receipt(cur,case,state,context["catalog"][command.parameters["evidence_id"]],
                        person.sub,settings,now)
            cur.execute("INSERT INTO dive_revision(case_id,version,actor,action,payload) VALUES(%s,%s,%s,%s,%s)",
                        (case_id, case["version"]+1, person.sub, command.action, Jsonb(state)))
            if command.action not in {"approve","milestone","recommend"}:
                invalidate_round(cur, case)
            cur.execute("UPDATE review_approval SET valid=false WHERE case_id=%s AND valid", (case_id,))
            if case["state"] == "ready_for_external_review":
                case["state"] = "in_review"
            case["deep_verified"] = (
                set(state.get("decisions", {})) == set(questions.QUESTIONS)
                and reviews.ready(state, context)
            )
            case.update(deep_summary=questions.summary(state), version=case["version"]+1,
                        readiness=None, approval_basis_hash=None)
            event(cur, case, person.sub, dict(command_id=str(uuid4()),type="investigation",
                  evidence_refs=[bundle["bundle_id"]], parameters={},
                  reason=" · ".join([command.action, *[k+" "+q["status"] for k,q in case["deep_summary"].items()]])), command.version)
        cur.execute("INSERT INTO dive_access(case_id,version,actor,operation) VALUES(%s,%s,%s,%s)",
                    (case_id,case["version"],person.sub,command.action if command else "read"))
        output = projection(state, context)
        if not output["restricted"]:
            output["related"] = comparison.project(context["comparison"],state,context,now)
        output["reports"] = None if output["restricted"] else reports.project(cur, state, context, now)
        return dict(version=case["version"], source=proof, editable=editable and not output["restricted"],
                    today=now.date().isoformat(), **output)
