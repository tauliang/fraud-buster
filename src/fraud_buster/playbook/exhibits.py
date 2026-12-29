"""Descriptive exhibits. No thresholds, case IDs or sampling units are changed."""
from collections import Counter, defaultdict
from itertools import groupby
from operator import itemgetter

import duckdb

from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import evaluate_growth, month_index
from fraud_buster.investigations.curation import _valid_npi
from fraud_buster.playbook.attribution import history


def concentration(cells):
    """A missing servicing ID is never a provider, even if it dominates a row."""
    known = Counter()
    total = largest = 0
    for cell in cells:
        lines = cell['released_lines']
        total += lines
        largest = max(largest, lines)
        identifier, status = npi(cell['servicing_npi'])
        if status == 'structurally_valid':
            known[identifier] += lines
    identified = sum(known.values())
    return dict(largest_cell_share=largest / total if total else None,
                known_concentration=max(known.values()) / identified if identified else None,
                coverage=identified / total if total else None)


def episodes(flags):
    """Stable runs at source, rule, biller, code and publication status grain."""
    fields = itemgetter('source_revision_id', 'rule_hash', 'billing_npi', 'hcpcs')

    def key(row):
        return (*fields(row), row['end_month'] >= '2024-01')

    result = []
    for _, group in groupby(sorted(flags, key=lambda r: (*key(r), r['end_month'])), key):
        previous = None
        for row in group:
            end = month_index(row['end_month'])
            if previous == end:
                raise ValueError('Duplicate flagged month')
            if previous is None or end != previous + 1:
                result.append([])
            result[-1].append(row)
            previous = end
    return result


def peers(path, subject, window, revision):
    """Rebuild the aggregate comparison. Keep identifiers inside the query."""
    with duckdb.connect(config={'threads': 2, 'memory_limit': '512MB'}) as db:
        complete, incomplete, above = db.execute(f"""
            WITH cells AS (
                SELECT trim(BILLING_PROVIDER_NPI_NUM) AS biller,
                       nullif(trim(SERVICING_PROVIDER_NPI_NUM),'') AS partner,
                       CLAIM_FROM_MONTH AS m, TOTAL_CLAIM_LINES AS lines, TOTAL_PATIENTS AS patients,
                       count(*) OVER (PARTITION BY biller,partner,m) AS copies
                FROM read_parquet(?) WHERE HCPCS_CODE = ? AND CLAIM_FROM_MONTH BETWEEN ? AND ?
            ), monthly AS (
                SELECT biller,m,sum(lines) AS n
                FROM cells WHERE biller <> ? AND {_valid_npi('biller')}
                    AND patients >= 12 AND lines >= patients AND copies=1
                    AND regexp_full_match(m,'[0-9]{{4}}-(0[1-9]|1[0-2])')
                GROUP BY biller,m
            ), history AS (
                SELECT biller,list(n ORDER BY m) AS counts FROM monthly GROUP BY biller
            ), ratios AS (
                SELECT len(counts) AS months,list_min(counts[7:9]) AS low,
                       list_sort(counts[1:6]) AS base FROM history
            )
            SELECT count(*) FILTER (months=9),count(*) FILTER (months<9),
                   count(*) FILTER (months=9 AND low>2*(base[3]+base[4]))
            FROM ratios
        """, [str(path), subject['code'], window['start_month'], window['end_month'],
              subject['npi']]).fetchone()
    return dict(version=1, status='descriptive' if complete else 'unavailable',
                reason='Same code and dates. No adjustment for geography, case mix or reporting.',
                source_revision_id=revision, excluded_subject=subject['npi'], code=subject['code'],
                window=window, complete=complete, incomplete=incomplete, above_four=above,
                comparison='all_three_months_strictly_above_four_times_median_without_volume_floor')


def timeline(rows, subject, rule, end_month, *, version=2):
    """Pin only the contiguous episode containing the selected observation."""
    if type(version) is not int or version not in (1, 2):
        raise ValueError('Unsupported episode version')
    monthly = defaultdict(list)
    totals = Counter()
    for row in rows:
        monthly[row['service_month']].append(row)
        totals[row['service_month']] += row['released_lines']
    flags = []
    for end in sorted(monthly):
        if month_index(end) < 8:
            continue
        calculation = evaluate_growth(totals, end, rule)
        if calculation['outcome'] != 'completed_with_signals':
            continue
        months = calculation['baseline_months'] + calculation['scoring_months']
        cells = [r for m in months for r in monthly[m]]
        first = cells[0]
        flags.append(dict(
            billing_npi=subject['npi'], hcpcs=subject['code'], rule_hash=calculation['rule_hash'],
            source_revision_id=first['source_revision_id'], start_month=months[0], end_month=end,
            counts=[totals[m] for m in months], baseline=calculation['baseline_median']['display'],
            calculation=calculation, rows=len(cells),
            rows_hash=canonical_id('episode_rows', {'rows': cells}),
            first_row={k: first[k] for k in ('source_row_id','row_group','row_in_group','physical_ordinal')},
            **concentration(monthly[end])))
    windows = next((group for group in episodes(flags)
                    if any(r['end_month'] == end_month for r in group)), [])
    if version == 2:
        for window in windows:
            calculation = window['calculation']
            dates = calculation['baseline_months'] + calculation['scoring_months']
            window['attribution'] = history([r for m in dates for r in monthly[m]], window['end_month'])
    return {'version': version, 'windows': windows}
