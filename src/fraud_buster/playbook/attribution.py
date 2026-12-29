"""Line-weighted coverage, independent of priority and the R001 count trigger."""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import month_index, month_name


def pattern(values):
    """Only classify complete histories. Never impute an absent month."""
    if len(values) != 9 or None in values:
        return "incomplete"
    if values == [0] * 9:
        return "persistent_absence"
    if values == [1] * 6 + [0] * 3:
        return "loss_at_onset"
    return "complete" if values == [1] * 9 else "mixed"


def _month(month, cells):
    if not cells:
        return dict(
            month=month,
            status="missing",
            released_lines=None,
            identified_lines=None,
            coverage=None,
            source=None,
        )
    cells.sort(key=lambda row: row["physical_ordinal"])
    first = cells[0]
    lines = sum(c["released_lines"] for c in cells)
    usable = sum(
        c["released_lines"]
        for c in cells
        if npi(c["servicing_npi"])[1] == "structurally_valid"
    )
    status = (
        "unavailable"
        if not lines
        else "none"
        if not usable
        else "full"
        if usable == lines
        else "partial"
    )
    return dict(
        month=month,
        status=status,
        released_lines=lines,
        identified_lines=usable,
        coverage=usable / lines if lines else None,
        source=dict(
            ordinal=first["physical_ordinal"],
            row_group=first["row_group"],
            row_in_group=first["row_in_group"],
            cell_count=len(cells),
            collection_hash=canonical_id("attribution_cells", {"rows": cells}),
        ),
    )


def history(rows, end_month):
    """Build from a single original, verified biller/code window."""
    end = month_index(end_month)
    monthly = defaultdict(list)
    seen = set()
    if len({(r["billing_npi"], r["hcpcs"], r["source_revision_id"]) for r in rows}) > 1:
        raise IntegrityFailure("Inconsistent provider, code or source revision")
    for row in rows:
        date = row["service_month"]
        key = row["physical_ordinal"]
        if (
            key in seen
            or not end - 8 <= month_index(date) <= end
            or type(row["released_lines"]) is not int
            or row["released_lines"] < 0
        ):
            raise IntegrityFailure("Invalid attribution row")
        seen.add(key)
        monthly[date].append(row)
    months = [
        _month(month_name(i), monthly[month_name(i)]) for i in range(end - 8, end + 1)
    ]
    return dict(
        version=1, months=months, pattern=pattern([m["coverage"] for m in months])
    )


def first_windows(db):
    """Use the checked monthly feature and episode relations, never individual ID lists."""
    return db.sql("""
        WITH histories AS (
          SELECT e.billing_npi,e.hcpcs,e.first_end,
                 list(m.known_role_fraction ORDER BY m.service_month) AS fractions,
                 count(DISTINCT m.service_month) AS n,
                 bool_or(m.period=e.first_end AND m.known_role_fraction=0
                         AND m.original_cells=1 AND m.counterparty_concentration=1) AS gap
            FROM episodes e LEFT JOIN monthly m
              ON m.billing_npi=e.billing_npi AND m.hcpcs=e.hcpcs
             AND m.period BETWEEN e.first_end - INTERVAL 8 MONTH AND e.first_end
            GROUP BY e.billing_npi,e.hcpcs,e.first_end
        )
        SELECT billing_npi,hcpcs,strftime(first_end,'%Y-%m'),fractions,n,gap FROM histories
    """)


def coverage_groups(db):
    """Classify once per original episode, independent of any alternative cutoff."""
    result = {}
    reader = first_windows(db)
    while batch := reader.fetchmany(1024):
        for biller, code, end, values, count, gap in batch:
            if (
                count != 9
                or len(values) != 9
                or any(v is not None and not 0 <= v <= 1 for v in values)
            ):
                raise IntegrityFailure("Unreconciled first window")
            result[biller, code, end] = (pattern(values), gap)
    return result


def replay(root):
    from fraud_buster.playbook import verify as v

    manifest = v.validate_manifest(
        json.loads((root / "build_root" / f"features-{v.PROTOCOL}.json").read_bytes())
    )
    v.require(
        manifest["manifest_id"] == v.FEATURE_ID and manifest["state"] == "complete",
        "Wrong feature release",
    )
    files = manifest["payload"]
    features = v.checked_files(root, files["feature_partitions"], v.PARTITIONS)
    candidates = v.checked_files(root, files["rule_candidates"], v.PARTITIONS)
    with (
        TemporaryDirectory(prefix="attribution-") as temp,
        duckdb.connect(
            config=dict(
                threads=2,
                memory_limit="1800MB",
                temp_directory=temp,
                preserve_insertion_order=False,
            )
        ) as db,
    ):
        growth, preliminary = v._episodes(db, candidates)
        v.require(
            growth == v.EXPECTED["growth"]
            and preliminary == v.EXPECTED["preliminary_windows"],
            "Wrong growth population",
        )
        db.read_parquet(features).create_view("monthly")
        groups = coverage_groups(db)
    v.require(len(groups) == growth["episodes"], "Incomplete episode reconstruction")
    return summarize(growth, groups)


def summarize(growth, groups):
    from collections import Counter

    labels = Counter(label for label, gap in groups.values() if gap)
    return dict(
        first_windows=len(groups),
        all_window_gaps=growth["ambiguous"],
        affected_first_windows=sum(labels.values()),
        patterns=dict(sorted(labels.items())),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    print(json.dumps(replay(parser.parse_args().root), indent=2))
