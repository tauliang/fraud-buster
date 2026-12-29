"""Read-only R001 discovery within one authorized billing history."""

from statistics import median

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.detection.growth import evaluate_growth, month_index, month_name
from fraud_buster.detection.registry import validate_rule


def validate_history(history, rule):
    """Require the pinned calendar and default screen, including the volume floor."""
    cfg = validate_rule(rule)["config"]
    if (
        rule["rule_id"] != "R001"
        or cfg["ratio_multiplier"] != "4"
        or cfg["minimum_lines"] != 100
    ):
        raise IntegrityFailure("Paired discovery requires the original R001 screen")
    data = {
        k: history[k]
        for k in (
            "source_sha256",
            "revision_id",
            "classification",
            "start_month",
            "end_month",
            "codes",
        )
    }
    if (
        canonical_id("hcpcs_history", data) != history["history_id"]
        or history["anchor"] not in history["codes"]
    ):
        raise IntegrityFailure("Billing history differs from its verified inputs")
    start = month_index(history["start_month"])
    if month_index(history["end_month"]) - start != 8:
        raise IntegrityFailure("Expected a nine-month window")
    for rows in history["codes"].values():
        if len(rows) < 9 or any(
            r["month"] != month_name(start + i) or r["follow_up"] != (i >= 9)
            for i, r in enumerate(rows)
        ):
            raise IntegrityFailure("Unexpected service month or follow-up boundary")


def _growth(rows, rule):
    screen = rows[:9]
    calc = evaluate_growth(
        {r["month"]: r["released_lines"] for r in screen}, screen[-1]["month"], rule
    )
    middle = calc["baseline_median"]
    baseline = middle["numerator"] / middle["denominator"] if middle else None
    qualifies = calc["outcome"] == "completed_with_signals"
    return dict(
        qualified=qualifies,
        baseline_median=baseline,
        monthly_passes=calc["trigger"]["monthly_passes"],
        baseline_counts=calc["baseline_counts"],
        scoring_counts=calc["scoring_counts"],
        mean_over_baseline=sum(calc["scoring_counts"]) / 3 / baseline
        if baseline
        else None,
        onset=screen[6]["month"] if qualifies else None,
    )


def _attribution(rows):
    # Assessment of the original window is independent from any later recovery.
    values = [
        r["identified_lines"] / r["released_lines"] if r["released_lines"] else None
        for r in rows
    ]
    original = values[:9]
    loss = None
    if None in original:
        pattern = "incomplete"
    elif original == [0] * 9:
        pattern = "persistent_absence"
    elif original == [1] * 9:
        pattern = "stable"
    elif original[:6] != [1] * 6:
        pattern = "mixed"
    else:
        loss = next(i for i in range(6, 9) if values[i] < 1)
        if loss > 6:
            pattern = "delayed_loss"
        else:
            pattern = "complete_loss" if original[6:] == [0] * 3 else "partial_loss"
    recovery = None
    if loss is not None:
        low = values[loss]
        for i, value in enumerate(values[loss + 1 :], start=loss + 1):
            if value is None:
                continue
            if value > low:
                recovery = i
                break
            low = value
    return dict(
        pattern=pattern,
        first_loss=rows[loss]["month"] if loss is not None else None,
        first_recovery=rows[recovery]["month"] if recovery is not None else None,
        recovery=("full" if values[recovery] == 1 else "partial")
        if recovery is not None
        else None,
        months=[
            {
                key: r[key]
                for key in ("month", "released_lines", "identified_lines", "follow_up")
            }
            for r in rows
        ],
    )


def _pair(history, rule, companion, growth):
    codes = sorted([history["anchor"], companion])
    rows = history["codes"]
    combined = []
    for i in range(9):
        counts = [rows[c][i]["released_lines"] for c in codes]
        combined.append(None if None in counts else sum(counts))
    if all(growth[c]["qualified"] for c in codes):
        kind = "joint_growth"
    elif None in combined:
        kind = "incomplete"
    elif any(growth[c]["qualified"] for c in codes) and all(
        n == median(combined[:6]) for n in combined[6:]
    ):
        kind = "flat_combined_volume"
    else:
        kind = "no_joint_growth"
    # Cell digests incorporate the original revision and physical coordinates.
    # Hash these in code order, so the keys never depend on which lead was opened.
    months = {
        rows[codes[0]][i]["month"]: canonical_id(
            "pair_cells", {c: rows[c][i]["source_digest"] for c in codes}
        )
        for i in range(9)
    }
    identity = dict(
        codes=codes,
        revision_id=history["revision_id"],
        rule_hash=rule["rule_hash"],
        months=months,
    )
    return dict(
        episode_id=canonical_id("paired_growth", identity),
        kind=kind,
        codes=codes,
        companion=companion,
        revision_id=history["revision_id"],
        rule_hash=rule["rule_hash"],
        onset=rows[codes[0]][6]["month"] if kind == "joint_growth" else None,
        end_month=history["end_month"],
        growth={c: growth[c] for c in codes},
        attribution={c: _attribution(rows[c]) for c in codes},
        scoring_cells={
            m: dict(digest=months[m], lines=combined[i])
            for i, m in enumerate(months)
            if i >= 6
        },
    )


def assess(history, rule, companion):
    """Compare a specific companion even if the second code did not trigger."""
    validate_history(history, rule)
    if companion == history["anchor"] or companion not in history["codes"]:
        raise ValueError("Choose another observed procedure code")
    growth = {
        c: _growth(history["codes"][c], rule) for c in [history["anchor"], companion]
    }
    return _pair(history, rule, companion, growth)


def discover(history, rule):
    """Use only the nine selected months and the existing R001 test for eligibility."""
    validate_history(history, rule)
    growth = {code: _growth(rows, rule) for code, rows in history["codes"].items()}
    if not growth[history["anchor"]]["qualified"]:
        return []
    return [
        _pair(history, rule, c, growth)
        for c in sorted(growth)
        if c != history["anchor"] and growth[c]["qualified"]
    ]


def episodes(pairs):
    """Union overlapping scoring months without adding a line twice.

    Subsequent windows join only through an identical observed pair of source
    cells for a shared scoring month. A gap or a different biller starts a new run.
    """
    groups = []
    owners = {}
    for pair in sorted(pairs, key=lambda p: (p["end_month"], p["episode_id"])):
        if pair["kind"] != "joint_growth":
            continue
        cells = pair["scoring_cells"]
        keys = [
            (
                pair["revision_id"],
                pair["rule_hash"],
                tuple(pair["codes"]),
                m,
                cell["digest"],
            )
            for m, cell in cells.items()
        ]
        index = next((owners[k] for k in keys if k in owners), len(groups))
        if index == len(groups):
            groups.append(dict(codes=pair["codes"], window_ids=[], released_lines=0))
        group = groups[index]
        if pair["episode_id"] in group["window_ids"]:
            continue
        group["window_ids"].append(pair["episode_id"])
        for key in keys:
            if key not in owners:
                group["released_lines"] += cells[key[-2]]["lines"]
                owners[key] = index
    return groups
