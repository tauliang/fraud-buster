"""Compare four offline R001 cutoffs on the same frozen Medicaid release."""

import argparse
from collections.abc import Mapping
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

import duckdb

from fraud_buster.contracts.identity import canonical_id
from fraud_buster.detection.registry import resolve_rule, validate_rule
from fraud_buster.investigations.contracts import validate_manifest
from fraud_buster.operations.qualification import BASELINES
from fraud_buster.playbook import verify
from fraud_buster.playbook.exhibits import episodes
from fraud_buster.playbook.verify import require

CUTOFFS = (4, 5, 6, 8)
SOURCE_SHA256, RELEASE_DATE = BASELINES["hcpcs"][2:]
EXPECTED_ELIGIBLE = 53_812_792
EXPECTED_TOTALS = {
    4: (73_466, 37_694, 16_324),
    5: (46_119, 24_167, 11_382),
    6: (31_143, 16_580, 8_413),
    8: (16_883, 9_084, 5_253),
}


@dataclass(frozen=True, slots=True, repr=False)
class Run:
    """One private episode with parallel end-month and observation references."""

    billing_npi: str
    hcpcs: str
    months: tuple[str, ...]
    observation_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Replay:
    """Trusted operator result. Publish only summary, never the whole object."""

    release: str
    versions: Mapping[int, str]
    runs: Mapping[int, tuple[Run, ...]] = field(repr=False)
    summary: dict
    feature_paths: tuple[str, ...] = field(default=(), repr=False)


# The archived feature files store the integer sum of the two middle values as
# DOUBLE. Reject ambiguous sums before conversion. Never compare rounded ratios.
_ELIGIBLE = """period_status='primary_2018_2023' AND eligibility='evaluable'
    AND baseline_months=6 AND scoring_months=3 AND baseline_twice>0"""
_ATTRIBUTES = """observation_id, source_population_id, billing_npi, hcpcs,
    service_month, minimum_scoring_lines, baseline_twice"""
_BASELINE_HASH = "fc7371a6e9f2b0895fa1396b77d79364978bafe94b2d2f83ffc5b915b39e1faa"


def _manifest(root, stage, expected):
    path = root / "build_root" / f"{stage}-{verify.PROTOCOL}.json"
    require(path.resolve() == path and path.stat().st_size <= 2**20, "Invalid threshold input")
    result = validate_manifest(json.loads(path.read_bytes()))
    require(
        result["stage"] == stage and result["state"] == "complete" and result["manifest_id"] == expected,
        "Unexpected campaign revision",
    )
    return result


def _rules(commit, supplied):
    rules = {
        k: resolve_rule("R001", dict(implementation_commit=commit, ratio_multiplier=str(k))) for k in CUTOFFS
    }
    baseline = rules[4]
    if supplied is not None:
        require(validate_rule(supplied) == baseline, "Expected the archived 4x R001 rule")
    require(
        baseline["rule_version"] == "1" and baseline["config_hash"] == _BASELINE_HASH,
        "Unknown R001 version",
    )
    return rules


def _screen(db, features, candidates, populations):
    """Reconcile calendar eligibility and stored observations before alternatives."""
    db.read_parquet(features).create_view("monthly")
    db.read_parquet(candidates).create_view("saved")
    eligible, lo, hi, invalid = db.sql(f"""
        SELECT count(*), min(source_population_id), max(source_population_id),
               count(*) FILTER (WHERE ({_ELIGIBLE} AND baseline_twice=trunc(baseline_twice)
                    AND baseline_twice<9007199254740992 AND minimum_scoring_lines>=0
                    AND source_population_id IS NOT NULL
                    AND service_month BETWEEN '2018-09' AND '2023-12') IS NOT TRUE)
        FROM monthly WHERE period_status='primary_2018_2023' AND eligibility='evaluable'
    """).fetchone()
    require(
        eligible == EXPECTED_ELIGIBLE and lo == hi and lo in populations and not invalid,
        "Incomplete or mismatched eligible observations",
    )
    # All alternatives are stricter than 4x. Materialize only the maximum candidate
    # set after screening every eligible observation. DuckDB compares integers.
    db.execute(f"""CREATE TEMP TABLE baseline AS
        SELECT {_ATTRIBUTES} FROM monthly WHERE {_ELIGIBLE}
        AND minimum_scoring_lines>=100
        AND minimum_scoring_lines::HUGEINT*2>baseline_twice::HUGEINT*4""")
    db.execute(f"""CREATE TEMP VIEW recorded AS SELECT {_ATTRIBUTES} FROM saved
        WHERE period_status='primary_2018_2023' AND hypothesis='persistent_growth'""")
    mismatch = db.sql("""
        (FROM baseline EXCEPT ALL FROM recorded)
        UNION ALL (FROM recorded EXCEPT ALL FROM baseline)
        LIMIT 1
    """).fetchone()
    size, distinct_ids = db.sql("SELECT count(*), count(DISTINCT observation_id) FROM baseline").fetchone()
    require(
        not mismatch and size == distinct_ids == EXPECTED_TOTALS[4][0], "Saved candidates and replay disagree"
    )
    preliminary = db.sql("""SELECT count(*) FROM saved WHERE period_status='preliminary_2024'
                         AND hypothesis='persistent_growth'""").fetchone()[0]
    require(preliminary == verify.EXPECTED["preliminary_windows"], "Unexpected preliminary snapshot")
    return eligible, lo, preliminary


def _runs(db, k, version):
    flags = [
        dict(
            billing_npi=biller,
            hcpcs=code,
            end_month=end,
            observation_id=observation,
            source_revision_id=SOURCE_SHA256,
            rule_hash=version,
        )
        for biller, code, end, observation in db.execute(
            """
            SELECT billing_npi,hcpcs,service_month,observation_id
            FROM baseline
            WHERE minimum_scoring_lines::HUGEINT*2>baseline_twice::HUGEINT*?
        """,
            [k],
        ).fetchall()
    ]
    return tuple(
        Run(
            group[0]["billing_npi"],
            group[0]["hcpcs"],
            tuple(f["end_month"] for f in group),
            tuple(f["observation_id"] for f in group),
        )
        for group in episodes(flags)
    )


def _aggregate(groups, multiplier, version):
    windows = sum(len(run.months) for run in groups)
    billers = len({run.billing_npi for run in groups})
    require((windows, len(groups), billers) == EXPECTED_TOTALS[multiplier], "Unexpected threshold counts")
    # Group boundaries are significant. IDs alone would not detect a bridged gap.
    digest = canonical_id(
        "threshold_membership_v1",
        dict(
            release=SOURCE_SHA256,
            version=version,
            episodes=[list(run.observation_ids) for run in groups],
        ),
    )
    return dict(
        multiplier=multiplier,
        config_hash=version,
        membership_hash=digest,
        windows=windows,
        episodes=len(groups),
        billers=billers,
    )


def replay(root: Path, *, rule: dict | None = None) -> Replay:
    """Recreate four research settings. Do not modify the registry or review archive."""
    root = root.resolve(strict=True)
    protocol = _manifest(root, "protocol", verify.PROTOCOL)
    manifest = _manifest(root, "features", verify.FEATURE_ID)
    cfg = protocol["payload"]["config"]
    require(
        protocol["config_hash"] == manifest["config_hash"]
        and cfg["start_month"] == "2018-01"
        and cfg["test_end"] == "2023-12"
        and [s["sha256"] for s in cfg["sources"] if s["key"] == "hcpcs"] == [SOURCE_SHA256],
        "Incompatible feature release",
    )
    rules = _rules(cfg["transform_commit"], rule)
    versions = {k: rules[k]["config_hash"] for k in CUTOFFS}
    store = root / "artifact_root" / "objects" / "sha256"
    require(store.resolve() == store, "Invalid artifact store")
    parts = manifest["payload"]
    features = verify.checked_files(root, parts["feature_partitions"], verify.PARTITIONS)
    candidates = verify.checked_files(root, parts["rule_candidates"], verify.PARTITIONS)
    with (
        TemporaryDirectory(prefix="buster-cutoffs-") as spill,
        duckdb.connect(
            config=dict(
                memory_limit="2GB",
                threads=2,
                preserve_insertion_order=False,
                temp_directory=spill,
                max_temp_directory_size="20GB",
            )
        ) as db,
    ):
        eligible, source, prelim = _screen(db, features, candidates, manifest["input_ids"])
        runs = {k: _runs(db, k, version) for k, version in versions.items()}

    hashes = {
        role: hashlib.sha256(b"".join(bytes.fromhex(a["sha256"]) for a in parts[role])).hexdigest()
        for role in ("feature_partitions", "rule_candidates")
    }
    # Bind the observation set to all verified feature bytes and the common filter.
    population = dict(
        manifest=verify.FEATURE_ID,
        source_population_id=source,
        eligible=eligible,
        eligibility=_ELIGIBLE,
        start_month=cfg["start_month"],
        end_month=cfg["test_end"],
        source_sha256=SOURCE_SHA256,
        feature_hash=hashes["feature_partitions"],
    )
    summary = dict(
        **population,
        observation_set=canonical_id("threshold_population_v1", population),
        mode="retrospective",
        release_date=RELEASE_DATE,
        as_of=cfg["as_of"],
        transform_commit=cfg["transform_commit"],
        protocol=verify.PROTOCOL,
        replay_code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        protocol_config_hash=protocol["config_hash"],
        partition_hashes=hashes,
        verified_partitions=len(features) + len(candidates),
        preliminary_windows_excluded=prelim,
        rule_id="R001",
        rule_version=rules[4]["rule_version"],
        rule_hash=rules[4]["rule_hash"],
        comparison="strict_greater_than",
        minimum_lines=100,
        cutoffs=[_aggregate(runs[k], k, versions[k]) for k in CUTOFFS],
    )
    return Replay(SOURCE_SHA256, MappingProxyType(versions), MappingProxyType(runs), summary, tuple(features))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Local campaign root")
    result = replay(parser.parse_args(argv).root)
    print(json.dumps(result.summary, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
