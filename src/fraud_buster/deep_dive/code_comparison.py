"""Frozen, descriptive pair comparisons for authorized operator preprocessing."""

import duckdb

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive.code_history import load_history
from fraud_buster.deep_dive.related_codes import _growth, validate_history
from fraud_buster.detection.growth import month_name, month_index
from fraud_buster.evidence.provider import source_path
from fraud_buster.investigations.curation import _valid_npi
from fraud_buster.playbook.comparison import MIN_BILLERS


def _controls(history, codes, rule):
    complete = {}
    missing = 0
    for code, series in history["codes"].items():
        rows = series[:9]
        if all(
            r["released_lines"] is not None and r["released_lines"] > 0 for r in rows
        ):
            complete[code] = rows
        else:
            missing += sum(
                r["missing_id_lines"]
                for r in rows[6:]
                if r["missing_id_lines"] is not None
            )
    controls = [rows[6:] for c, rows in complete.items() if c not in codes]
    count = len(history["codes"])
    return dict(
        published_codes=count,
        complete_codes=len(complete),
        qualifying_growth_codes=sum(
            _growth(rows, rule)["qualified"] for rows in complete.values()
        ),
        controls=dict(
            complete=len(controls),
            full_surge=sum(
                all(r["identified_lines"] == r["released_lines"] for r in rows)
                for rows in controls
            ),
            surge_lines=sum(r["released_lines"] for rows in controls for r in rows),
            surge_usable=sum(r["identified_lines"] for rows in controls for r in rows),
            incomplete_codes=count - len(complete),
            incomplete_surge_missing=missing,
        ),
    )


# For six positive baseline counts, four times their median equals twice
# the sum of their two middle values. Stay in integer arithmetic.
_QUERY = f"""
WITH cells AS (
    SELECT trim(BILLING_PROVIDER_NPI_NUM) AS biller, HCPCS_CODE AS code,
           CLAIM_FROM_MONTH AS m, TOTAL_CLAIM_LINES AS n,
           nullif(trim(SERVICING_PROVIDER_NPI_NUM),'') AS servicer,
           count(*) OVER (PARTITION BY biller,code,m,servicer) AS copies
    FROM read_parquet($path)
    WHERE HCPCS_CODE IN ($first, $second) AND CLAIM_FROM_MONTH BETWEEN $start AND $finish
), monthly AS (
    SELECT biller, code, m, sum(n) AS lines,
           sum(IF({_valid_npi("servicer")},n,0)) AS usable,
           sum(IF(servicer IS NULL,n,0)) AS missing,
           bool_or(copies>1 OR n IS NULL OR n<0 OR NOT regexp_full_match(m,'[0-9]{{4}}-(0[1-9]|1[0-2])')) AS malformed
    FROM cells GROUP BY biller, code, m
), series AS (
    SELECT biller,code, count(*)=9 AND min(lines)>0 AS complete,
           list_sort(list(lines) FILTER (WHERE m<$change)) AS baseline,
           min(lines) FILTER (WHERE m>=$change) AS low,
           bool_and(usable=lines) FILTER (WHERE m<$change) AS full_before,
           bool_and(missing>0) FILTER (WHERE m>=$change) AS absent_each,
           bool_or(malformed) AS malformed
    FROM monthly GROUP BY biller,code
), billers AS (
    SELECT biller,coalesce({_valid_npi("biller")}, false) AS valid_id,
           count(*)=2 AND bool_and(complete) AS eligible,
           bool_and(low>=100 AND low>2*(baseline[3]+baseline[4])) AS growth,
           bool_and(full_before) AS full_before,bool_and(absent_each) AS absent_each,
           bool_or(malformed) AS malformed
    FROM series GROUP BY biller
), cohorts AS (
    SELECT *, valid_id AND eligible AND (NOT $exclude OR biller<>$subject) AS included
    FROM billers
)
SELECT count(*) FILTER(WHERE malformed) AS errors,
       count(*) FILTER(WHERE valid_id AND eligible AND biller<>$subject) AS other_eligible,
       count(*) FILTER(WHERE NOT valid_id) AS excluded_invalid,
       count(*) FILTER(WHERE valid_id AND NOT eligible) AS excluded_incomplete,
       count(*) FILTER(WHERE included) AS both_complete,
       count(*) FILTER(WHERE included AND growth) AS both_growth,
       count(*) FILTER(WHERE included AND full_before) AS both_full_before,
       count(*) FILTER(WHERE included AND full_before AND absent_each) AS both_full_before_then_missing_each_month,
       count(*) FILTER(WHERE included AND full_before AND absent_each AND growth) AS both_growth_and_change
FROM cohorts
"""


def _peers(bundle, codes, exclude_index):
    start = bundle["window"]["start_month"]
    change = month_name(month_index(start) + 6)
    index = bundle["subject"]["npi"]
    try:
        params = dict(
            path=str(source_path(bundle["source"])),
            first=codes[0],
            second=codes[1],
            start=start,
            finish=bundle["window"]["end_month"],
            change=change,
            exclude=exclude_index,
            subject=index,
        )
        with duckdb.connect(config={"threads": 2, "memory_limit": "1GB"}) as db:
            query = db.execute(_QUERY, params)
            counts = dict(
                zip(
                    [field[0] for field in query.description],
                    query.fetchone(),
                    strict=True,
                )
            )
    except (duckdb.Error, OSError, ValueError):
        raise IntegrityFailure("Unable to verify the peer cohort") from None
    if counts.pop("errors"):
        raise IntegrityFailure("Malformed or duplicate cells in peer cohort")
    # Both views must pass the disclosure threshold after removing the index.
    # Never return totals or exclusion counts for a suppressed cohort.
    if counts.pop("other_eligible") < MIN_BILLERS:
        return dict.fromkeys(counts) | dict(suppressed=True)
    return counts | dict(suppressed=False)


def compare(bundle, history, companion, *, exclude_index=False):
    """Pin both comparisons to the same scope. No filtering or member output."""
    if (
        type(exclude_index) is not bool
        or companion not in history["codes"]
        or companion == history["anchor"]
    ):
        raise ValueError(
            "Expected a second observed code and a Boolean index exclusion"
        )
    rule = bundle["rule"]
    validate_history(history, rule)
    # Re-read the protected release to prevent a substituted biller or hand-edited cohort.
    follow = len(history["codes"][history["anchor"]]) - 9
    if load_history(bundle, follow_months=follow) != history:
        raise IntegrityFailure("Comparison differs from the authorized history")
    codes = sorted([history["anchor"], companion])
    report = dict(
        codes=codes,
        source_sha256=history["source_sha256"],
        revision_id=history["revision_id"],
        classification=history["classification"],
        program=bundle["subject"]["program"],
        role=bundle["subject"]["role"],
        start_month=history["start_month"],
        end_month=history["end_month"],
        rule_version=rule["rule_version"],
        rule_hash=rule["rule_hash"],
        eligibility="Positive published counts in each of nine months on both codes.",
        growth_test="Each of the final three months reaches 100 lines and exceeds four times the median of the first six months.",
        id_test="Full coverage in six baseline months, then some missing IDs each month, on both codes.",
        limitation="Exploratory pair selected after examining the lead. This comparison cannot establish fraud probability, incidence or independent corroboration.",
        index_included=not exclude_index
        and all(
            r["released_lines"] is not None and r["released_lines"] > 0
            for code in codes
            for r in history["codes"][code][:9]
        ),
        peers=_peers(bundle, codes, exclude_index),
        **_controls(history, codes, rule),
    )
    return report | dict(comparison_id=canonical_id("descriptive_code_pair", report))
