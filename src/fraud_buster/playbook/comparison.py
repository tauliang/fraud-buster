"""Read-only R001 episode comparisons. Only the aggregate report is exportable."""

import argparse
import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa

from fraud_buster.contracts.errors import Forbidden
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.detection.growth import month_index
from fraud_buster.investigations.io import digest
from fraud_buster.playbook.attribution import coverage_groups
from fraud_buster.playbook.thresholds import CUTOFFS, Replay, Run, replay
from fraud_buster.playbook.verify import require

SCOPE = dict(
    dataset="hcpcs",
    program="Medicaid",
    provider_role="billing",
    cohort="threshold-evaluation",
)
PATTERNS = {"complete", "persistent_absence", "loss_at_onset", "mixed", "unknown"}
MIN_BILLERS = 11
PAGE_SIZE = 20


@dataclass(frozen=True, slots=True)
class Rate:
    release: str
    version: str
    code: str
    start: str
    end: str
    flags: int
    eligible: int
    as_of: str


def _validate(source, cutoff, code, start, end):
    if (
        type(cutoff) is not int
        or cutoff not in CUTOFFS
        or not re.fullmatch("[A-Z0-9]{5}", code)
    ):
        raise ValueError("Unknown threshold or service code")
    if not all(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m) for m in (start, end)) or not (
        source.summary["start_month"] <= start <= end <= source.summary["end_month"]
    ):
        raise ValueError("Invalid comparison period")


def _permit(billers):
    if billers < MIN_BILLERS:
        raise Forbidden("Cohort unavailable for disclosure")


def checked_paths(source: Replay):
    """Bind every later read to the ordered partition hashes of the frozen replay."""
    hashes = hashlib.sha256()
    for filename in source.feature_paths:
        require(not Path(filename).is_symlink(), "Feature input redirected")
        hashes.update(bytes.fromhex(digest(filename)))
    require(hashes.hexdigest() == source.summary["feature_hash"], "Changed feature archive")
    return list(source.feature_paths)


def rate(source: Replay, cutoff: int, code: str, start: str, end: str) -> Rate:
    """Window-level rate input for the offline trial. Never mix episode and window counts."""
    _validate(source, cutoff, code, start, end)
    with duckdb.connect(config={"threads": 2}) as db:
        db.read_parquet(checked_paths(source)).create_view("monthly")
        eligible, billers = db.execute(
            """
            SELECT count(*),count(DISTINCT billing_npi) FROM monthly
            WHERE period_status='primary_2018_2023' AND eligibility='evaluable'
            AND hcpcs=? AND service_month BETWEEN ? AND ?
        """,
            [code, start, end],
        ).fetchone()
    _permit(billers)
    flags = sum(
        start <= m <= end
        for run in source.runs[cutoff]
        if run.hcpcs == code
        for m in run.months
    )
    require(flags <= eligible, "Invalid flag denominator")
    return Rate(
        source.release,
        source.versions[cutoff],
        code,
        start,
        end,
        flags,
        eligible,
        source.summary["as_of"],
    )


@dataclass(frozen=True, slots=True, repr=False)
class Change:
    original: Run
    pieces: tuple[Run, ...]
    coverage: str

    @property
    def category(self):
        return (
            "lost"
            if not self.pieces
            else "retained"
            if len(self.pieces) == 1
            else "split"
        )


def histories(source: Replay):
    """Use the original first window even if a surviving piece starts much later."""
    with (
        TemporaryDirectory() as temp,
        duckdb.connect(
            config=dict(
                threads=2,
                memory_limit="1800MB",
                temp_directory=temp,
                preserve_insertion_order=False,
            )
        ) as db,
    ):
        db.read_parquet(checked_paths(source)).create_view("monthly")
        db.register(
            "originals",
            pa.Table.from_pylist(
                [
                    dict(billing_npi=r.billing_npi, hcpcs=r.hcpcs, first=r.months[0])
                    for r in source.runs[4]
                ]
            ),
        )
        db.sql("""CREATE VIEW episodes AS SELECT billing_npi,hcpcs,
                  strptime("first",'%Y-%m')::date first_end FROM originals""")
        return coverage_groups(db)


def _indexed(runs):
    index = {}
    seen = set()
    for i, run in enumerate(runs):
        require(
            run.months and len(run.months) == len(run.observation_ids), "Incomplete run"
        )
        for j, (month, ref) in enumerate(
            zip(run.months, run.observation_ids, strict=True)
        ):
            key = (run.billing_npi, run.hcpcs, month_index(month))
            require(ref not in seen and key not in index, "Repeated observation")
            require(key[2] == month_index(run.months[0]) + j, "Nonconsecutive months")
            seen.add(ref)
            index[key] = (i, ref)
    for (npi, code, m), (i, _) in index.items():
        require(
            index.get((npi, code, m - 1), (i,))[0] == i, "Adjacent runs must be joined"
        )
    return index


def compare(source: Replay, cutoff: int, groups=None) -> tuple[Change, ...]:
    if type(cutoff) is not int or cutoff not in CUTOFFS[1:]:
        raise ValueError("Choose 5, 6 or 8")
    baseline = source.runs[4]
    originals = _indexed(baseline)
    alternatives = source.runs[cutoff]
    parents = {}
    for key, (piece, ref) in _indexed(alternatives).items():
        parent, recorded = originals.get(key, (None, None))
        require(parent is not None and recorded == ref, "Unknown surviving window")
        require(
            parents.setdefault(piece, parent) == parent, "Run crosses parent boundary"
        )
    pieces = [[] for _ in baseline]
    for i, run in enumerate(alternatives):
        pieces[parents[i]].append(run)
    if groups is None:
        groups = histories(source)
    result = []
    for run, children in zip(baseline, pieces, strict=True):
        pattern, _ = groups.get(
            (run.billing_npi, run.hcpcs, run.months[0]), (None, None)
        )
        result.append(
            Change(
                run,
                tuple(sorted(children, key=lambda r: r.months)),
                pattern if pattern in PATTERNS else "unknown",
            )
        )
    return tuple(result)


def _inspect(change, version):
    def windows(run):
        return [
            dict(month=m, reference=ref)
            for m, ref in zip(run.months, run.observation_ids, strict=True)
        ]

    run = change.original
    return dict(
        parent=canonical_id(
            "comparison_parent_v1",
            dict(version=version, windows=list(run.observation_ids)),
        ),
        code=run.hcpcs,
        coverage=change.coverage,
        category=change.category,
        original=windows(run),
        surviving=[windows(piece) for piece in change.pieces],
    )


def _count(before, after):
    return dict(baseline=before, candidate=after, delta=after - before)


def report(
    source,
    cutoff,
    changes,
    *,
    code="",
    start="",
    end="",
    category="",
    coverage="",
    page=None,
):
    summary = source.summary
    first, last = summary["start_month"], summary["end_month"]
    _validate(source, cutoff, code or "00000", start or first, end or last)
    if (
        cutoff == 4
        or coverage not in PATTERNS | {""}
        or category not in {"", "lost", "retained", "split"}
    ):
        raise ValueError("Unknown comparison group")
    selected = [
        c
        for c in changes
        if (not code or code == c.original.hcpcs)
        and (not coverage or coverage == c.coverage)
        and (not category or category == c.category)
        and (start or first) <= c.original.months[0] <= (end or last)
    ]
    billers = {c.original.billing_npi for c in selected}
    _permit(len(billers))
    if page is not None:
        if type(page) is not int or page < 1:
            raise ValueError("Invalid page")
        stop = page * PAGE_SIZE
        return dict(
            items=[
                _inspect(c, source.versions[4])
                for c in selected[stop - PAGE_SIZE : stop]
            ],
            more=stop < len(selected),
        )
    runs = [piece for c in selected for piece in c.pieces]
    retained = sum(c.category == "retained" for c in selected)
    splits = [c for c in selected if c.category == "split"]
    parts = sum(len(c.pieces) for c in splits)
    require(len(runs) == retained + parts, "Unreconciled episode counts")
    return dict(
        report=dict(
            release=source.release,
            release_date=summary["release_date"],
            start_month=first,
            end_month=last,
            baseline_version=source.versions[4],
            candidate_version=source.versions[cutoff],
            cutoff=cutoff,
            preliminary_windows_excluded=summary["preliminary_windows_excluded"],
            filters=dict(
                code=code, start=start, end=end, category=category, coverage=coverage
            ),
            windows=_count(
                sum(len(c.original.months) for c in selected),
                sum(len(r.months) for r in runs),
            ),
            episodes=_count(len(selected), len(runs)),
            billers=_count(len(billers), len({r.billing_npi for r in runs})),
            lost=len(selected) - retained - len(splits),
            retained=retained,
            shortened=sum(
                c.category == "retained" and c.original.months != c.pieces[0].months
                for c in selected
            ),
            split=len(splits),
            split_parts=parts,
            investigation_benefit="unmeasured",
        )
    )


def load_reports(root):
    source = replay(root)
    groups = histories(source)
    return source, {k: compare(source, k, groups) for k in CUTOFFS[1:]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    source, results = load_reports(parser.parse_args().root)
    print(
        json.dumps(
            [report(source, k, rows)["report"] for k, rows in results.items()], indent=2
        )
    )
