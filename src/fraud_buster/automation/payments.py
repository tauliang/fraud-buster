"""Protected, edition-bound traces. Raw linkage keys stay inside the case worker."""
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.api.auth import principal
from fraud_buster.automation.packet import received, _time
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import paired_review, registry
from fraud_buster.deep_dive.payments import validate


class Finding(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    group_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["unresolved", "distinct_services", "confirmed_duplicate"]
    reason: str = Field(min_length=1, max_length=500)


def summary(report):
    """Never store a trace or amount on a general case or in the public projection."""
    return dict(status=report["status"], unresolved=report["unresolved"], verified_cents=None,
                gap=report["gap"], groups=[], roots=[], evidence_refs=report["evidence_refs"])


def _payer_support(refs, payer, edition, candidates):
    """An independent, exact payer determination must name the redundant final root."""
    expected = {row.line.line_id: root for row, root in candidates}
    matches = set()
    for ref in refs:
        if ref.payer != payer or ref.source_type != "audit" or ref.question_id != "volume":
            continue
        findings = ref.payload.get("payer_determinations")
        if not isinstance(findings, list):
            continue
        for finding in findings:
            if (isinstance(finding, dict) and finding.get("evidence_id") == edition
                    and isinstance(finding.get("line_ids"), list)
                    and all(isinstance(i,str) for i in finding["line_ids"])
                    and sorted(finding["line_ids"]) == sorted(expected)
                    and isinstance(finding.get("duplicate_line_id"), str)
                    and finding["duplicate_line_id"] in expected):
                matches.add((ref.edition().evidence_id, expected[finding["duplicate_line_id"]]["id"]))
    return matches.pop() if len(matches) == 1 else (None, None)


def _root(decision, scope, edition, policies):
    line = decision.line
    identity = canonical_id("paid_root", dict(edition=edition, key=list(line.local_key)))
    events = []
    for item in line.events:
        rule = policies.get((*line.scope, item.code))
        events.append(dict(
            id=canonical_id("payment_event", dict(root=identity, event=item.event_id)),
            sequence=item.sequence, kind=item.kind, code=item.code, decided_on=item.decided_on,
            amount_cents=item.amount_cents if decision.net is not None else None,
            units=item.covered_units, policy_version=rule.version if rule else None,
            effective_start=rule.effective_start if rule else None,
            end_exclusive=rule.end_exclusive if rule else None))
    return dict(**scope, id=identity, status=decision.status, reason=decision.reason,
                units=line.units, covered_units=decision.units, modifiers=sorted(line.modifiers),
                service_date=line.service_date, events=events, currency="USD",
                encounter=canonical_id("payment_encounter", dict(edition=edition,
                    payer=scope["payer"], encounter=line.encounter_key)) if line.encounter_key else None,
                linkage="incomplete" if decision.net is None or not line.encounter_key else "linked",
                net_paid_cents=decision.net)


def _group(rows, reason, scope, edition, ctx):
    ids = sorted(root["id"] for _, root in rows)
    key = canonical_id("paid_comparison", dict(roots=ids, edition=edition))
    payer_ref, duplicate = None, None
    if reason == "possible_repeat":
        payer_ref, duplicate = _payer_support(ctx.get("payer_records", []),
                                             rows[0][0].line.payer, edition, rows)
    prior = next((d for d in reversed(ctx.get("dispositions", [])) if d["group_id"] == key), None)
    decision = None
    if prior and prior.get("payer_evidence_id") == payer_ref:
        decision = prior["decision"]
    return dict(**scope, id=key, roots=ids, reason=reason, decision=decision,
                payer_evidence_id=payer_ref, duplicate_root=duplicate, can_confirm=bool(payer_ref))


def _compare(rows, scope, edition, ctx):
    by_encounter = defaultdict(list)
    for decision, root in rows:
        by_encounter[decision.line.encounter_key].append((decision, root))
    if len(rows) == 1:
        rows[0][1]["reason"] = "no_matching_root"
        return []
    if None in by_encounter:
        return [_group(rows, "insufficient_linkage", scope, edition, ctx)]
    groups = []
    for same in by_encounter.values():
        if len(same) == 1:
            same[0][1]["reason"] = "separate_encounters"
            continue
        basis = {(d.line.claim_key, d.line.split_basis) for d, _ in same}
        split = len(basis) == 1 and same[0][0].line.split_basis
        groups.append(_group(same, "documented_split" if split else "possible_repeat",
                             scope, edition, ctx))
    return groups or [_group(rows, "separate_encounters", scope, edition, ctx)]


def reconcile(context):
    records = received(context)
    ids = [ref.edition().evidence_id for ref in records]
    result = dict(status="unavailable", gap="Obtain an authorized, adjudicated payment ledger.",
                  versions=[], groups=[], roots=[], evidence_refs=ids,
                  classification=context.get("classification", "published"), currency="USD",
                  verified_cents=None, confirmed_error_cents=None, potential_exposure_cents=None,
                  recovered_cents=None, unresolved=0)
    if not records:
        return result
    for ref in context.get("payer_records", []):
        if (not isinstance(ref, registry.Reference) or ref.case_id != context["case_id"] or
                ref.classification != context["classification"] or
                _time(ref.available_at) > _time(context["as_of"])):
            raise Forbidden("Incompatible payer evidence")
        principal(context["actor"]).require_scope(ref.scope.model_dump())
    review = paired_review.review(context["codes"], records, context["classification"])
    result.update(versions=review["versions"])
    current = review["versions"][-1]["version"]
    record = next(r for r in records if r.version == current)
    edition = record.edition().evidence_id
    batch = validate(paired_review._Batch, record.payload["paired_review"])
    if not batch.lines:
        return result
    policies = {p.key:p for p in batch.policies}
    decisions = paired_review._decisions(batch, policies)
    # Match the aliases in paired_review, even when handoff-only contributors precede a payer.
    programs, payers = {}, {}
    for program, payer, _, _ in sorted(t.key for t in batch.handoffs):
        programs.setdefault(program, f"Program {len(programs)+1}")
        payers.setdefault((program,payer), f"Payer {len(payers)+1}")
    roots, groups = result["roots"], result["groups"]
    for (program,payer,month,code), rows in sorted(decisions.items()):
        scope = dict(program=programs.setdefault(program, f"Program {len(programs)+1}"),
                     payer=payers.setdefault((program,payer), f"Payer {len(payers)+1}"),
                     month=month, code=code)
        candidates = defaultdict(list)
        for decision in rows:
            root = _root(decision, scope, edition, policies)
            roots.append(root)
            if decision.status != "paid" or decision.net is None:
                continue
            line = decision.line
            match = (line.patient_key, line.service_date, line.clinician_key,
                     tuple(sorted(line.modifiers)), line.units)
            candidates[match].append((decision, root))
        for matched in candidates.values():
            groups.extend(_compare(matched, scope, edition, context))
    unresolved = sum(r["net_paid_cents"] is None for r in roots)
    unresolved += sum(not item["roots"] for code in review["codes"] for item in code["ledger"])
    amounts = {root["id"]: root["net_paid_cents"] for root in roots}
    errors, exposure = 0, 0
    for group in groups:
        if group["decision"] == "confirmed_duplicate":
            errors += amounts[group["duplicate_root"]]
        elif group["reason"] == "possible_repeat" and group["decision"] != "distinct_services":
            unresolved += 1
            balances = [amounts[root] for root in group["roots"]]
            exposure += sum(balances) - min(balances)
        elif group["reason"] == "insufficient_linkage":
            unresolved += 1
    return result | dict(status="review_required" if unresolved else "reconciled",
                         gap="Review unresolved roots and obtain payer evidence." if unresolved else None,
                         verified_cents=None if unresolved else sum(amounts.values())-errors,
                         confirmed_error_cents=errors or None, potential_exposure_cents=exposure or None,
                         unresolved=unresolved)


def protected_context(case, person, classification, now, state, catalog):
    """Use only received, still approved evidence. Never use a newer unreceived file."""
    records, payer = [], []
    registry.require_scopes(person, state["requests"])
    for request in state["requests"]:
        if request["conflict"] or request["question_id"] != "volume":
            continue
        for receipt in request["history"]:
            key = receipt["evidence_id"]
            ref = catalog.get(key)
            if not ref or ref.edition().evidence_id != key or ref.case_id != case["case_id"]:
                raise Forbidden("Payment authority changed")
            if "paired_review" in ref.payload:
                records.append(ref)
            elif receipt in registry.current_history(request):
                payer.append(ref)
    return dict(actor=person.model_dump(), codes=["97530","97110"], classification=classification,
                case_id=case["case_id"], as_of=now.isoformat(), paired_records=records,
                payer_records=payer, dispositions=state.get("payment_dispositions", []))


def record(state, parameters, now, context):
    """Called only inside the existing protected workspace command and case lock."""
    finding = Finding.model_validate(parameters)
    case, person = context["case"], context["person"]
    ctx = protected_context(case, person, context["proof"]["classification"], now, state, context["catalog"])
    report = reconcile(ctx)
    group = next((g for g in report["groups"] if g["id"] == finding.group_id), None)
    if (not group or group["reason"] != "possible_repeat"
            or finding.decision == "confirmed_duplicate" and not group["can_confirm"]):
        raise IdempotencyConflict("An eligible current group and specific payer support are required")
    events = [e["id"] for r in report["roots"] if r["id"] in group["roots"] for e in r["events"]]
    state.setdefault("payment_dispositions", []).append(finding.model_dump() | dict(
        actor=person.sub, recorded_at=now.isoformat(), version=case["version"]+1,
        roots=group["roots"], transactions=events, evidence_refs=report["evidence_refs"],
        payer_evidence_id=group["payer_evidence_id"]))
