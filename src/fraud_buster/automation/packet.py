"""Build a scoped, replayable investigation packet from immutable case pins.

The context is assembled by the server. Never accept a client-supplied source,
scope, previously computed fact or callable. Readers see only projections.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import UTC, datetime
import re

from fraud_buster.api.auth import DataScope, principal
from fraud_buster.cases.service import authorize, review_role
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import paired_review, source
from fraud_buster.deep_dive.registry import Reference
from fraud_buster.detection.growth import month_index, month_name

POLICY = "packet.v1"
# Explicit, aggregate-only columns for optional operator-approved sources.
COLUMNS = {
    "network": ("observed_links", "covered_months", "eligible_links"),
    "enrollment": ("enrolled", "baseline_members", "members", "caseload", "baseline_caseload"),
    "organization": ("active", "affiliations", "expansion_documented"),
    "capacity": ("staff_hours", "scheduled_hours", "required_hours", "service_days",
                 "documented_days", "authorized_units", "billed_units", "modifiers_valid"),
}


def _time(value):
    when = datetime.fromisoformat(value)
    if len(value) == 10:
        return when.replace(tzinfo=UTC, hour=23, minute=59, second=59, microsecond=999999)
    if when.utcoffset() is None:
        raise ValueError("A cutoff timestamp needs a time zone")
    return when


def _digest(kind, data, key):
    return canonical_id(kind, {k: v for k, v in data.items() if k != key})


def verify(packet):
    try:
        return (isinstance(packet, dict) and packet.get("policy") == POLICY
                and packet["packet_id"] == _digest(POLICY, packet, "packet_id")
                and all(row["id"] == _digest("packet_fact", row, "id") for row in packet["facts"]))
    except (KeyError, TypeError, ValueError):
        return False


def exhibit(packet, identity, case, actor):
    """Reauthorize both the live case and the requested exhibit, including secondary scopes."""
    person = principal(actor)
    review_role(person)
    authorize(person, case)
    if verify(packet) and (packet["case_id"], packet["version"]) == (case["case_id"], case["version"]):
        for row in packet["facts"]:
            if row["id"] == identity:
                for scope in row["scopes"]:
                    person.require_scope(scope)
                return row
    raise IntegrityFailure("Exhibit unavailable. Refresh the case packet.")


def received(context):
    """Restrict already-received registry records to this case and time boundary."""
    person = principal(context["actor"])
    review_role(person)
    records = []
    for ref in context.get("paired_records", []):
        if (not isinstance(ref, Reference) or ref.case_id != context["case_id"]
                or ref.classification != context["classification"]):
            raise Forbidden("Incompatible protected evidence")
        person.require_scope(ref.scope.model_dump())
        if "paired_review" in ref.payload and _time(ref.available_at) <= _time(context["as_of"]):
            records.append(ref)
    return records


def _paired(context, records):
    report = paired_review.review(context["codes"], records, context["classification"])
    for code in report["codes"]:
        for row in [code, *code["ledger"]]:
            row.pop("net_paid_cents", None)
    return dict(codes=report["codes"], classification=report["classification"],
                versions=report["versions"])


def _comparison(report, bundle, window):
    if not (report and source.is_episode(bundle) and
            bundle["coverage"]["classification"] == report["classification"] == "historical" and
            bundle["coverage"]["release"] == report["release"] == source.RELEASE and
            report["baseline_start"] == window[0] and report["window_end"] == window[-1] and
            report["contract_version"] == 1):
        return None
    # Follow-up observations from March through August belong to a different window.
    def aggregate(item):
        return {k: v for k, v in item.items() if type(v) is int}

    return dict(
        billers_including_index=aggregate(report["billers_including_index"]),
        other_codes=aggregate(report["other_codes"]),
        codes={k: {period: aggregate(report["codes"][k][period]) for period in ("baseline", "scoring")}
               for k in ("97530", "97110")},
        version=report["contract_version"])


def _origin(case):
    for pin in case.get("provider_refs", []):
        bundle = pin["bundle"]
        calc = bundle["calculation"]
        yield pin, pin["subject"], pin["window"], calc | calc.get("trigger", {})
    for pin in case["signals"]:
        signal = pin["signal"]
        yield pin, signal["subject"], signal, signal["trigger"]


def _series(rows, subject, months, trigger, codes, cutoff):
    """Do not impute zero, or merge rows for ambiguous identities."""
    values, units, peers = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    code = subject["code"]
    pinned = trigger.get("baseline_counts", []) + trigger.get("scoring_counts", [])
    values[code].update(zip(months, pinned))
    for row in rows:
        if (row["month"] not in months or not row.get("npi")
                or row.get("program", subject["program"]) != subject["program"]
                or row.get("role", subject["role"]) != subject["role"]
                or (row.get("available_at") and _time(row["available_at"]) > cutoff)):
            continue
        key, month = row["code"], row["month"]
        count = row.get("count")
        if type(count) is not int or count < 0 or row.get("suppressed"):
            count = None
        if row["npi"] == subject.get("npi"):
            if not re.fullmatch("[A-Z0-9]{5}", key):
                continue
            values[key].setdefault(month, count)
            if type(row.get("units")) is int and count is not None:
                units[key][month] = row["units"]
        elif key == code and count is not None:
            peers[row["npi"]][month] = count
    complete = [r for r in peers.values() if len(r) == len(months) == 9]
    above = sum(min(r[m] for m in months[-3:]) > 2 * sum(sorted(r[m] for m in months[:6])[2:4])
                for r in complete)
    peer = dict(complete=len(complete), incomplete=len(peers)-len(complete), above_four=above)
    series = {}
    for key in dict.fromkeys([code, *codes, *sorted(values)]):
        series[key] = dict(months=months, counts=[values[key].get(m) for m in months],
                           units=[units[key].get(m) for m in months],
                           missing_months=[m for m in months if values[key].get(m) is None])
    return series, peer


def _fetch(kind, spec):
    data = spec["fetch"]() if "fetch" in spec else spec["data"]
    return {k: data[k] for k in COLUMNS[kind] if type(data.get(k)) in (bool, int)}


def build(case, context):
    person = principal(context["actor"])
    review_role(person)
    authorize(person, case)
    case_id = case["case_id"]
    if context.get("case_id", case_id) != case_id:
        raise Forbidden("Case and source context differ")
    pin, subject, window, trigger = next(_origin(case))
    scope = DataScope.model_validate(pin["scope"]).model_dump()
    bundle = pin.get("bundle", {})
    as_of = context["as_of"]
    cutoff = _time(as_of)
    release = bundle.get("coverage", {}).get("release") or context.get("release") or as_of
    if _time(release) > cutoff:
        raise Forbidden("Release is after the investigation cutoff")
    months = [month_name(i) for i in range(month_index(window["start_month"]),
                                            month_index(window["end_month"])+1)]
    comparison = _comparison(context.get("comparison"), bundle, months)
    codes = context.get("codes") or []
    if comparison:
        codes = sorted(comparison["codes"])
    series, peers = _series(context.get("observations", []), subject, months, trigger, codes, cutoff)
    facts, gaps = [], []
    bases = dict(scope=scope, start_month=months[0], end_month=months[-1], as_of=as_of,
                 case_id=case_id, version=case["version"], bundle_id=pin["bundle_id"],
                 codes=list(series), policy=POLICY, release=release,
                 classification=bundle.get("coverage", {}).get("classification")
                 or context.get("classification", "published"))

    def add(kind, data, edition=pin["bundle_id"], date=release, scopes=None, dependencies=None):
        fact = dict(kind=kind, data=data, edition=edition, available_at=date,
                    retrieved_at=context.get("retrieved_at", as_of),
                    scopes=scopes or [scope], dependencies=dependencies or [pin["bundle_id"]])
        facts.append(fact | dict(id=canonical_id("packet_fact", fact)))

    def gap(kind, reason="source_unavailable"):
        gaps.append(dict(kind=kind, reason=reason))

    if any(not sub.get("npi") for _, sub, _, _ in _origin(case)):
        gap("identity", "unverified_identity")
    rows = pin.get("signal", {}).get("evidence_rows", {})
    add("observations", dict(codes=series, rows=rows.get("rows", bundle.get("rows")),
                             row_set_hash=rows.get("row_set_hash")))
    median = trigger.get("baseline_median")
    add("trigger", dict(code=subject["code"], baseline_median=median.get("display") if
                        isinstance(median, dict) else median,
                        rule_hash=pin.get("signal", bundle.get("rule", {})).get("rule_hash"),
                        **{k: trigger[k] for k in ("minimum_lines", "ratio_multiplier",
                            "monthly_passes", "comparison") if k in trigger}))
    prior = [item["bundle_id"] for item, sub, w, _ in _origin(case) if sub == subject
             and sub.get("npi") and w["end_month"] < months[-1] and
             DataScope.model_validate(item["scope"]).model_dump() == scope]
    add("history", dict(prior_signals=len(prior), coverage="current_case"), dependencies=[
        pin["bundle_id"], *prior])
    peer = bundle.get("peer_context") or {}
    if peer.get("complete"):
        peers = {k: peer.get(k) for k in ("complete", "incomplete", "above_four", "version")}
    if peers["complete"] or peers["incomplete"]:
        add("peers", peers | dict(excludes_subject=True, comparison="same_code_same_months"))
    elif not comparison:
        gap("peers")
    if comparison:
        add("comparison", comparison, canonical_id("comparison", context["comparison"]), release)
    if len(series) < 2:
        gap("related_codes")
    records = received(context | dict(case_id=case_id))
    if records:
        ids = [r.edition().evidence_id for r in records]
        add("paired", _paired(context, records), ids[-1], records[-1].available_at,
            [r.scope.model_dump() for r in records], ids)
    elif len(codes) == 2:
        gap("paired", "protected_records_unavailable")

    # A cache hit is valid only for the exact input window, source revision and current grants.
    old = context.get("previous")
    cache = {f["kind"]: f for f in old["facts"]} if verify(old) and all(
        old.get(k) == v for k, v in bases.items()) else {}
    pool = ThreadPoolExecutor(max_workers=min(4, max(1, context.get("workers", 4))))
    pending = {}
    try:
        for kind in COLUMNS:
            spec = context.get("sources", {}).get(kind)
            if not spec:
                gap(kind)
                continue
            grant = DataScope.model_validate(spec["scope"]).model_dump()
            try:
                person.require_scope(grant)
            except Forbidden:
                gap(kind, "access_denied")
                continue
            if (_time(spec["available_at"]) > cutoff or spec.get("month", months[-1]) > months[-1]):
                gap(kind, "after_cutoff")
                continue
            hit = cache.get(kind)
            if (hit and hit["edition"] == spec["edition"] and hit["scopes"] == [grant]
                    and hit["available_at"] == spec["available_at"]):
                facts.append(hit)
            else:
                pending[kind] = (pool.submit(_fetch, kind, spec), spec, grant)
        done, _ = wait([p[0] for p in pending.values()], timeout=context.get("budget_seconds", 5))
        for kind, (job, spec, grant) in pending.items():
            if job not in done:
                gap(kind, "timed_out")
            elif job.exception():
                gap(kind, "query_failed")
            elif not job.result():
                gap(kind)
            else:
                add(kind, job.result(), spec["edition"], spec["available_at"], [grant])
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    failures = sum(g["reason"] in {"query_failed", "timed_out"} for g in gaps)
    excluded = sum(g["reason"] == "access_denied" for g in gaps)
    metrics = dict(prepared=len(facts), applicable=len(facts)+len(gaps)-excluded,
                   unavailable=len(gaps)-failures, failed=failures, target_pct=90,
                   first_usable_ms=context.get("first_usable_ms"))
    packet = bases | dict(facts=sorted(facts, key=lambda row: row["kind"]),
                          gaps=gaps, metrics=metrics)
    return packet | dict(packet_id=canonical_id(POLICY, packet))
