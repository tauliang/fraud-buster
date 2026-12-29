"""Protected, preregistered comparison of two R001 queues and a separate diagnostic sample.

This module is for the study operator. Only the existing neutral review packet
ever crosses the reviewer boundary. There is deliberately no promotion action.
"""

from collections import Counter
import json
from datetime import date
from math import comb
from pathlib import Path

import duckdb
import pyarrow as pa
from psycopg.rows import dict_row

from fraud_buster.api.auth import principal
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.investigations.entity_groups import feature_grouping
from fraud_buster.investigations.io import config, require_inputs
from fraud_buster.investigations.lineage import require_predecessors
from fraud_buster.playbook import review
from fraud_buster.playbook.comparison import checked_paths, compare, SCOPE
from fraud_buster.playbook.review_metrics import _evidence
from fraud_buster.playbook.thresholds import replay
from fraud_buster.playbook.verify import PROTOCOL, require

KIND = "threshold_study_v1"
METHODS = ("baseline", "candidate")
STRATA = ("lost", "retained", "split")


def _draw(frame, seed, purpose, size):
    """A simple random sample of runs without replacement. Collapse siblings after drawing."""

    def order(pair):
        return canonical_id(
            "study_draw_v1", dict(seed=seed, purpose=purpose, run=pair[0])
        )

    total = len(frame)
    drawn = sorted(frame, key=order)[:size]
    ids = list(dict.fromkeys(parent for _, parent in drawn))
    # A parent with m runs has inclusion probability 1 - C(N-m,n)/C(N,n).
    counts = Counter(parent for _, parent in frame)
    n = len(drawn)
    probabilities = {
        str(m): (1 - comb(total - m, n) / comb(total, n))
        for m in sorted(set(counts.values()))
    }
    return dict(
        population=total,
        requested=size,
        draws=n,
        shortfall=size - n,
        parents=ids,
        collapsed=n - len(ids),
        probability_by_multiplicity=probabilities,
        selected_runs=[run for run, _ in drawn],
    )


def sample(changes, related, excluded, seed, queue_size, diagnostic_size):
    omitted = {related.get(n, n) for n in excluded}
    frames = {g: [] for g in METHODS + STRATA}
    eligible = {}
    for change in changes:
        original = change.original
        entity = related.get(original.billing_npi, original.billing_npi)
        if entity in omitted:
            continue
        parent = original.observation_ids[0]
        eligible[parent] = (change, entity)
        frames["baseline"].append((parent, parent))
        frames[change.category].append((parent, parent))
        for piece in change.pieces:
            frames["candidate"].append((piece.observation_ids[0], parent))
    draws = {
        g: _draw(
            rows,
            seed,
            "queues" if g in METHODS else g,
            queue_size if g in METHODS else diagnostic_size,
        )
        for g, rows in frames.items()
    }
    selected = sorted({parent for d in draws.values() for parent in d["parents"]})
    observations = {}
    for parent in selected:
        c, entity = eligible[parent]
        r = c.original
        observations[parent] = dict(
            billing_npi=r.billing_npi,
            identity_group=entity,
            hcpcs=r.hcpcs,
            service_month=r.months[0],
            category=c.category,
            candidate_runs=len(c.pieces),
            flagged=True,
            original_windows=list(r.observation_ids),
            surviving_windows=[list(p.observation_ids) for p in c.pieces],
        )
    sets = [set(draws[k]["parents"]) for k in METHODS]
    entities = [
        {observations[o]["identity_group"] for o in members} for members in sets
    ]
    diagnostic = {o for g in STRATA for o in draws[g]["parents"]}
    return dict(
        draws=draws,
        observations=observations,
        overlapping_episodes=sorted(sets[0] & sets[1]),
        overlapping_entities=sorted(entities[0] & entities[1]),
        diagnostic_overlap=sorted(diagnostic & (sets[0] | sets[1])),
        excluded_providers=sorted(excluded),
        excluded_entities=sorted(omitted),
        excluded_episodes=len(changes) - len(eligible),
    )


def _measurements(paths, observations):
    if not observations:
        return
    with duckdb.connect(config={"threads": 2, "memory_limit": "1500MB"}) as db:
        db.read_parquet(paths).create_view("monthly")
        db.register("selected", pa.table({"observation_id": list(observations)}))
        rows = db.sql("""SELECT observation_id,billing_npi,hcpcs,service_month,
                              baseline_twice,minimum_scoring_lines
                       FROM monthly JOIN selected USING(observation_id)
                       WHERE eligibility='evaluable'""").fetchall()
    require(
        len(rows) == len(observations) == len({r[0] for r in rows}),
        "Missing selected observation",
    )
    for obs, npi, code, month, twice, minimum in rows:
        row = observations[obs]
        require(
            (npi, code, month)
            == (row["billing_npi"], row["hcpcs"], row["service_month"])
            and twice == int(twice) > 0
            and minimum >= 100
            and 2 * minimum > 4 * int(twice),
            "Baseline evidence changed",
        )
        row.update(baseline_twice=int(twice), minimum_scoring_lines=int(minimum))


def freeze(
    root,
    *,
    settings,
    showcase_receipt,
    cutoff,
    selection_date,
    seed,
    max_seconds,
    queue_size=20,
    diagnostic_size=10,
    minimum_entities=20,
):
    """Validate the archived campaign, then freeze a distinct operator-only plan."""
    root = Path(root).resolve(strict=True)
    source = replay(root)
    versions = {
        k: json.loads((root / "build_root" / f"{k}-{PROTOCOL}.json").read_bytes())
        for k in ("protocol", "qualified", "references", "features")
    }
    require(versions["protocol"]["manifest_id"] == PROTOCOL, "Unexpected campaign")
    require(
        versions["features"]["manifest_id"] == source.summary["manifest"],
        "Wrong feature revision",
    )
    return _freeze(
        source,
        compare(source, cutoff),
        cutoff,
        settings,
        versions,
        showcase_receipt=showcase_receipt,
        selection_date=selection_date,
        seed=seed,
        max_seconds=max_seconds,
        queue_size=queue_size,
        diagnostic_size=diagnostic_size,
        minimum_entities=minimum_entities,
        synthetic=False,
    )


def _freeze(
    source,
    changes,
    cutoff,
    settings,
    versions,
    *,
    showcase_receipt,
    selection_date,
    seed,
    max_seconds,
    queue_size,
    diagnostic_size,
    minimum_entities,
    synthetic,
):
    if (
        type(seed) is not int
        or not all(
            type(i) is int and i > 0
            for i in [queue_size, diagnostic_size, minimum_entities, max_seconds]
        )
        or minimum_entities > queue_size
    ):
        raise ValueError("Set both review budgets and an attainable minimum")
    if (
        date.fromisoformat(selection_date).isoformat() != selection_date
        or (not synthetic and selection_date > date.today().isoformat())
    ):
        raise ValueError("Expected an actual selection date")
    protocol = versions["protocol"]
    stages = {k: versions[k] for k in ("qualified", "references", "features")}
    cfg = config(protocol)
    require_inputs(protocol, *stages.values())
    for name, stage in stages.items():
        require(name == stage["stage"], "Invalid stage")
        require_predecessors(stage, stages, protocol)
    rule = resolve_rule("R001", dict(implementation_commit=cfg["transform_commit"]))
    candidate = resolve_rule(
        "R001",
        dict(
            implementation_commit=cfg["transform_commit"], ratio_multiplier=str(cutoff)
        ),
    )
    require(
        cutoff in (5, 6, 8)
        and rule["config_hash"] == source.versions[4]
        and candidate["config_hash"] == source.versions[cutoff],
        "Changed comparison rules",
    )
    metadata = next(m for m in cfg["sources"] if m["key"] == "hcpcs")
    require(
        metadata["sha256"] == source.release
        and source.summary["as_of"] == cfg["as_of"],
        "Wrong release",
    )
    require(
        selection_date >= max(cfg["as_of"], source.summary["release_date"]),
        "Inputs unavailable at selection",
    )
    path = Path(settings["raw_root"]) / metadata["filename"]
    dataset = "medicaid-provider-spending"
    revision = canonical_id(
        "dataset_revision", dict(dataset_id=dataset, artifact_hash=source.release)
    )
    native = dict(
        root=str(path.parent),
        uri=path.as_uri(),
        sha256=source.release,
        bytes=metadata["bytes"],
        dataset_id=dataset,
        revision_id=revision,
    )
    group_version, related, _ = feature_grouping(
        stages["features"], protocol, cfg, settings["artifact_root"]
    )
    sample_data = sample(
        changes,
        related,
        review._exclusions(showcase_receipt, synthetic),
        seed,
        queue_size,
        diagnostic_size,
    )
    observations = sample_data["observations"]
    _measurements(checked_paths(source), observations)
    corroboration = review.reference_evidence(
        observations, stages["references"]["payload"]["interval_facts"], cfg["as_of"]
    )
    plan = dict(
        kind=KIND,
        contract_version=1,
        synthetic=synthetic,
        mode="retrospective",
        scope=SCOPE
        | dict(
            cohort="fictional" if synthetic else "independent-threshold-review",
            revision_ids=[revision],
        ),
        source=native,
        release_date=source.summary["release_date"],
        selection_date=selection_date,
        campaign_as_of=cfg["as_of"],
        service_period=[cfg["start_month"], cfg["test_end"]],
        rule=rule,
        candidate=candidate,
        cutoff=cutoff,
        seed=seed,
        versions={k: v["manifest_id"] for k, v in versions.items()},
        group_version=group_version,
        exclusion_version=showcase_receipt["selection_id"]
        if showcase_receipt
        else None,
        stop=dict(
            max_seconds_per_method=max_seconds,
            queue_runs=queue_size,
            diagnostic_per_group=diagnostic_size,
            minimum_entities=minimum_entities,
            complete_pairs_required=True,
            independent_support_required=True,
            first_limit="time_or_fixed_draw_no_replacement",
        ),
        corroboration=corroboration,
        **sample_data,
    )
    return plan | dict(sample_id=canonical_id(KIND, plan))


def _group(plan, ids, evidence):
    concerns = set()
    unavailable = pending = reviewed = unresolved = seconds = missing = (
        disagreements
    ) = zero_time = 0
    for obs in ids:
        row = evidence.get(obs)
        if row is not None:
            seconds += row["seconds"]
        if not row or row.get("excluded"):
            unavailable += 1
            continue
        votes = row["outcomes"]
        if len(votes) != 2:
            pending += 1
            continue
        if len(set(row["reviewers"])) != 2:
            unavailable += 1
            continue
        reviewed += 1
        zero_time += row["seconds"] <= 0
        disagreements += votes[0] != votes[1]
        final = (
            votes[0] if votes[0] == votes[1] else row.get("adjudicated", "unresolved")
        )
        unresolved += final == "unresolved"
        if "supported_concern" in votes or final == "supported_concern":
            if (
                votes == ["supported_concern"] * 2
                and row.get("corroborated")
                and plan["corroboration"].get(obs)
            ):
                concerns.add(plan["observations"][obs]["identity_group"])
            else:
                missing += 1
    return dict(
        selected=len(ids),
        entities=len({plan["observations"][o]["identity_group"] for o in ids}),
        unavailable=unavailable,
        pending=pending,
        reviewed=reviewed,
        unresolved=unresolved,
        initial_disagreements=disagreements,
        missing_corroboration=missing,
        zero_time=zero_time,
        seconds=seconds,
        supported_concerns=len(concerns),
    )


def _summarize(plan, evidence):
    review.validate_plan(plan)
    require(
        plan["kind"] == KIND and evidence.keys() <= plan["observations"].keys(),
        "Unexpected study records",
    )
    draws = plan["draws"]
    stop = plan["stop"]
    totals = {k: _group(plan, d["parents"], evidence) for k, d in draws.items()}
    blocks = set()
    for k, metrics in totals.items():
        if draws[k]["shortfall"]:
            blocks.add("sample_shortfall")
        if any(
            metrics[x]
            for x in (
                "unavailable",
                "pending",
                "unresolved",
                "zero_time",
                "missing_corroboration",
            )
        ):
            blocks.add("incomplete_evidence")
        if k in METHODS:
            if metrics["entities"] < stop["minimum_entities"]:
                blocks.add("insufficient_entities")
            if metrics["seconds"] > stop["max_seconds_per_method"]:
                blocks.add("budget_exceeded")
            if not metrics["seconds"] or not metrics["supported_concerns"]:
                blocks.add("insufficient_support")
    if plan["synthetic"]:
        blocks.add("synthetic")
    queues = {k: totals[k] for k in METHODS}
    for m in queues.values():
        m["supported_per_hour"] = (
            None if blocks else m["supported_concerns"] * 3600 / m["seconds"]
        )
    lost = [o for o, r in plan["observations"].items() if r["category"] == "lost"]
    return dict(
        sample_id=plan["sample_id"],
        status="unmeasured" if blocks else "descriptive_only",
        reasons=sorted(blocks),
        live_cutoff=4,
        promotion_allowed=False,
        stop=stop,
        queues=queues,
        diagnostics={k: totals[k] for k in STRATA},
        sampled_lost_leads=_group(plan, lost, evidence),
        unique_work=_group(plan, list(plan["observations"]), evidence),
        queue_overlap=len(plan["overlapping_episodes"]),
        diagnostic_overlap=len(plan["diagnostic_overlap"]),
        shortfalls={k: d["shortfall"] for k, d in draws.items()},
    )


def report(connection, actor, plan, settings, *, attestations=None):
    """Only the study administrator can resolve bindings to private, independently signed outcomes."""
    person = principal(actor)
    person.require_action("analysis")
    review.validate_plan(plan)
    person.require_scope(plan["scope"])
    tokens = attestations or {}
    require(
        plan.get("kind") == KIND and tokens.keys() <= plan["observations"].keys(),
        "Incorrect threshold study",
    )
    evidence = {}
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        for obs in sorted(plan["observations"]):
            row = _evidence(
                connection, cursor, actor, plan, obs, settings, tokens.get(obs)
            )
            if row is not None:
                evidence[obs] = row
    return _summarize(plan, evidence)
