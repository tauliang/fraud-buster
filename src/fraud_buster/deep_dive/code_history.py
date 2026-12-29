"""Operator-only HCPCS histories from a trusted, already authorized dossier.

Keep the result (including per-cell coordinates) inside protected storage.
The CLI publishes only an aggregate reproduction of the historical pair.
"""

import argparse
from bisect import bisect_right
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.deep_dive import source
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.evidence.provider import _COLUMNS, _source, verify_provider_dossier
from fraud_buster.storage.mounts import artifact_path


def checked_path(pin):
    """Verify the complete file, including its revision ID, before either scan."""
    path = _source(pin)
    schema = pq.read_schema(path)
    if pin.get("columns", _COLUMNS) != _COLUMNS or any(
        schema.names.count(field) != 1
        or schema.field(field).type
        != (pa.int64() if key == "released_lines" else pa.string())
        for key, field in _COLUMNS.items()
    ):
        raise IntegrityFailure("HCPCS source schema differs from the pinned format")
    return path


def _read(pin, subject, start, end, through, frozen):
    path = checked_path(pin)
    offsets = []
    offset = 0
    with pq.ParquetFile(path) as parquet:
        for group in range(parquet.num_row_groups):
            offsets.append(offset)
            offset += parquet.metadata.row_group(group).num_rows
    records = defaultdict(lambda: defaultdict(list))
    seen = set()
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        reader = db.execute(
            """
            SELECT HCPCS_CODE, CLAIM_FROM_MONTH, SERVICING_PROVIDER_NPI_NUM,
                   TOTAL_CLAIM_LINES, file_row_number
            FROM read_parquet(?,file_row_number=true)
            WHERE BILLING_PROVIDER_NPI_NUM=? AND CLAIM_FROM_MONTH BETWEEN ? AND ?
            ORDER BY file_row_number
        """,
            [str(path), subject["npi"], start, through],
        )
        while batch := reader.fetchmany(8192):
            for code, month, servicer, lines, ordinal in batch:
                month_index(month)
                key = (code, month, servicer)
                if (
                    key in seen
                    or not code
                    or not code.strip()
                    or lines is None
                    or lines < 0
                ):
                    raise IntegrityFailure("Duplicate or invalid HCPCS source cell")
                seen.add(key)
                group = bisect_right(offsets, ordinal) - 1
                coordinate = dict(
                    revision_id=pin["revision_id"],
                    row_group=group,
                    row_in_group=ordinal - offsets[group],
                )
                locator = dict(
                    source_revision_id=pin["revision_id"],
                    row_group=group,
                    row_in_group=ordinal - offsets[group],
                    physical_ordinal=ordinal,
                    source_row_id=canonical_id("source_row", coordinate),
                )
                if code == subject["code"] and month <= end:
                    observed = dict(
                        billing_npi=subject["npi"],
                        servicing_npi=servicer,
                        hcpcs=code,
                        service_month=month,
                        released_lines=lines,
                        **locator,
                    )
                    if next(frozen, None) != observed:
                        raise IntegrityFailure(
                            "Original anchor differs from the case evidence"
                        )
                records[code][month].append(
                    dict(released_lines=lines, status=npi(servicer)[1], locator=locator)
                )
    if next(frozen, None) is not None:
        raise IntegrityFailure("Original anchor is missing source cells")
    return records


def _month(code, month, end, cells):
    total = sum(c["released_lines"] for c in cells)
    known = sum(
        c["released_lines"] for c in cells if c["status"] == "structurally_valid"
    )
    missing = sum(c["released_lines"] for c in cells if c["status"] == "missing")
    return dict(
        month=month,
        follow_up=month > end,
        source_cells=len(cells),
        released_lines=total if cells else None,
        identified_lines=known if cells else None,
        missing_id_lines=missing if cells else None,
        invalid_lines=total - known - missing if cells else None,
        coverage=known / total if total else None,
        source_digest=canonical_id(
            "code_month", dict(code=code, month=month, cells=cells)
        )
        if cells
        else None,
    )


def _assemble(bundle, follow_months):
    if not verify_provider_dossier(bundle, full=False):
        raise IntegrityFailure("A verified provider dossier is required")
    pin = bundle["source"]
    kind = bundle["coverage"].get("classification")
    if kind not in ("historical", "synthetic") or (kind == "historical") != (
        pin["sha256"] == source.PUBLISHER
    ):
        raise IntegrityFailure("Source classification differs from its digest")
    if source.is_episode(bundle):
        source.exhibit(bundle)
    subject = bundle["subject"]
    anchor = subject["code"]
    start = bundle["window"]["start_month"]
    end = bundle["window"]["end_month"]
    months = [month_name(month_index(start) + i) for i in range(9 + follow_months)]
    # The publisher scan is in physical order, as is the frozen row map.
    frozen = pq.read_table(artifact_path(bundle["row_map"])).to_pylist()
    records = _read(pin, subject, start, end, months[-1], iter(frozen))
    codes = {}
    locators = {}
    for code, series in sorted(records.items()):
        if not any(series.get(m) for m in months[:9]):
            continue
        codes[code] = [_month(code, m, end, series[m]) for m in months]
        locators[code] = {m: [c["locator"] for c in series[m]] for m in months}
    # Excluding the anchor from the key makes the same ordered history reproducible
    # from either lead. Input hashes and coordinates still change with the release.
    history = dict(
        source_sha256=pin["sha256"],
        revision_id=pin["revision_id"],
        classification=kind,
        start_month=start,
        end_month=end,
        codes=codes,
    )
    return history | dict(
        history_id=canonical_id("hcpcs_history", history),
        anchor=anchor,
        locators=locators,
    )


def load_history(bundle, *, follow_months=6):
    """Read one biller and retain only codes observed in the nine-month window."""
    if type(follow_months) is not int or not 0 <= follow_months <= 12:
        raise ValueError("Follow-up must be between zero and twelve months")
    try:
        return _assemble(bundle, follow_months)
    except (
        OSError,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        duckdb.Error,
        pa.ArrowException,
    ):
        raise IntegrityFailure(
            "Review the case pin and original HCPCS release"
        ) from None


def receipt(history, codes):
    """Allowlist aggregate fields and keep locators and row digests private."""
    result = {}
    for code in codes:
        series = history["codes"][code]
        baseline = [r["released_lines"] for r in series[:6]]
        result[code] = dict(
            baseline_median=None if None in baseline else median(baseline),
            months=[
                {
                    k: r[k]
                    for k in (
                        "month",
                        "released_lines",
                        "identified_lines",
                        "missing_id_lines",
                        "invalid_lines",
                        "follow_up",
                    )
                }
                for r in series
            ],
        )
    return dict(
        classification=history["classification"],
        source_sha256=history["source_sha256"],
        start_month=history["start_month"],
        end_month=history["end_month"],
        codes=result,
    )


def replay(root, raw_root):
    """Reuse #113 selection, including uniqueness before any count comparisons."""
    with TemporaryDirectory(prefix="code-history-") as tmp:
        bundle, _ = source._reconstruct(root, raw_root, Path(tmp).resolve())
        return receipt(load_history(bundle), [source.CODE, "97110"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--raw-root", required=True, type=Path)
    args = parser.parse_args()
    print(
        json.dumps(replay(args.root.resolve(), args.raw_root.resolve()), sort_keys=True)
    )
