"""Verify the historical Medicaid 97530 episode. The CLI emits aggregates only."""

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.rows import dict_row

from fraud_buster.api.auth import principal
from fraud_buster.cases.service import authorize, get_case, review_role
from fraud_buster.contracts.errors import Forbidden, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.curation.common import npi
from fraud_buster.detection.growth import evaluate_growth
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.evidence.provider import (
    _LOCATORS,
    _original_rows,
    build_provider_dossier,
    verify_provider_dossier,
)
from fraud_buster.investigations.contracts import validate_manifest
from fraud_buster.playbook.attribution import history
from fraud_buster.storage.mounts import artifact_path

SCOPE = dict(dataset="hcpcs", program="Medicaid", provider_role="billing", cohort="deep-dive-97530")
CONTRACT = "deep_dive_97530_v1"
RELEASE = "2026-02-09"
PUBLISHER = "f646d426126638dd0177cb14a86bfe7d7e9ed6b081a3e1c270bfe5070fb3fb94"
WINDOW = dict(start_month="2022-06", end_month="2023-02")
COUNTS = [74, 83, 109, 50, 48, 147, 569, 1065, 805]
CODE = "97530"


def is_episode(bundle):
    """Identify this workflow on a native case or dossier, including test simulations."""
    coverage = bundle.get("coverage")
    return isinstance(coverage, dict) and coverage.get("contract") == CONTRACT


def _source(raw_root, digest, size):
    dataset = "medicaid-provider-spending"
    revision = canonical_id("dataset_revision", dict(dataset_id=dataset, artifact_hash=digest))
    return dict(
        root=str(raw_root),
        uri=(raw_root / f"{dataset}.parquet").as_uri(),
        sha256=digest,
        bytes=size,
        revision_id=revision,
        dataset_id=dataset,
    )


def _build(source, biller, rule, counts, coverage, artifact_root):
    subject = dict(npi=biller, role="billing", program="Medicaid", code=CODE)
    rows = _original_rows(source, subject, WINDOW)
    return build_provider_dossier(
        source=source,
        subject=subject,
        scope=SCOPE | dict(revision_ids=[source["revision_id"]]),
        end_month=WINDOW["end_month"],
        locators=[{key: row[key] for key in _LOCATORS} for row in rows],
        monthly_counts=counts,
        rule=rule,
        hypothesis="Where did usable servicing IDs disappear, and is the growth in lines supported?",
        coverage=coverage,
        limitations=[
            "Released lines are not visits, units or patients.",
            "Structural identifier checks do not establish identity.",
            "The release alone cannot establish the cause, payer, intent or loss.",
        ],
        artifact_root=artifact_root,
        include_exhibits=True,
    )


def _monthly(rows):
    attribution = history(rows, WINDOW["end_month"])
    missing = Counter()
    for row in rows:
        if npi(row["servicing_npi"])[1] == "missing":
            missing[row["service_month"]] += row["released_lines"]
    previous = None
    for month in attribution["months"]:
        source = month.pop("source")
        count = month["released_lines"]
        absent = missing[month["month"]] if source else None
        month.update(
            source_cells=source["cell_count"] if source else 0,
            missing_id_lines=absent,
            invalid_lines=count - month["identified_lines"] - absent if source else None,
            over_prior_month=count / previous if previous and source else None,
        )
        previous = count
    return attribution


def exhibit(bundle):
    """Project an authorized, pinned case to aggregate evidence without subject or row keys."""
    if (
        not is_episode(bundle)
        or bundle.get("contract_version") != 2
        or not verify_provider_dossier(bundle, full=False)
    ):
        raise IntegrityFailure("Expected a pinned 97530 dossier")
    coverage = bundle["coverage"]
    digest = bundle["source"]["sha256"]
    kind = coverage.get("classification")
    if (
        kind not in ("synthetic", "historical")
        or (kind == "historical") != (digest == PUBLISHER)
        or (kind == "historical" and coverage.get("release") != RELEASE)
        or bundle["scope"] != SCOPE | dict(revision_ids=[bundle["source"]["revision_id"]])
    ):
        raise IntegrityFailure("Dossier classification differs from the pinned release")
    rows = pq.read_table(artifact_path(bundle["row_map"])).to_pylist()
    attr = _monthly(rows)
    months = attr["months"]
    calc = bundle["calculation"]
    windows = bundle["episode"]["windows"]
    if (
        bundle["window"] != WINDOW
        or bundle["subject"]["code"] != CODE
        or not windows
        or windows[0]["end_month"] != WINDOW["end_month"]
        or attr["pattern"] != "loss_at_onset"
        or [m["released_lines"] for m in months] != COUNTS
        or calc["outcome"] != "completed_with_signals"
        or calc["trigger"]["minimum_lines"] != 100
        or calc["trigger"]["ratio_multiplier"] != "4"
    ):
        raise IntegrityFailure(
            "Original rows or screening rule differ. Review the source before proceeding."
        )

    def totals(group):
        return {key: sum(m[key] for m in group) for key in ("identified_lines", "released_lines")}

    median = calc["baseline_median"]["numerator"] / calc["baseline_median"]["denominator"]
    mean = totals(months[6:])["released_lines"] / 3
    return dict(
        classification=kind,
        release=RELEASE if kind == "historical" else None,
        source_sha256=digest,
        code=CODE,
        first_affected_month=months[6]["month"],
        first_window_end=calc["end_month"],
        baseline_median=median,
        strict_cutoff=median * int(calc["trigger"]["ratio_multiplier"]),
        minimum_lines=calc["trigger"]["minimum_lines"],
        scoring_mean=mean,
        mean_over_baseline=mean / median,
        before=totals(months[:6]),
        after=totals(months[6:]),
        months=months,
    )


def _candidate(db):
    """Only consider starts of primary runs. Counts cannot break an identity tie."""
    groups = db.execute(
        """
        SELECT billing_npi, list(m.service_month ORDER BY m.service_month),
               list(m.known_role_fraction ORDER BY m.service_month),
               list(m.released_lines ORDER BY m.service_month)
        FROM episodes JOIN monthly m USING (billing_npi, hcpcs)
        WHERE hcpcs=? AND first_end=?::DATE AND m.period_status='primary_2018_2023'
          AND m.service_month BETWEEN ? AND ?
        GROUP BY billing_npi
    """,
        [CODE, WINDOW["end_month"] + "-01", WINDOW["start_month"], WINDOW["end_month"]],
    )
    match = None
    for biller, months, fractions, counts in groups.fetchall():
        if len(set(months)) != 9 or len(months) != 9:
            raise IntegrityFailure("Missing or duplicate months in the 97530 selection")
        if fractions == [1] * 6 + [0] * 3:
            if match is not None:
                raise IntegrityFailure("Ambiguous 97530 episode. Review multiple matches.")
            match = biller, dict(zip(months, counts, strict=True))
    if match is None:
        raise IntegrityFailure("No first-window 97530 episode with full-to-zero coverage")
    return match


def _check_screen(counts, rule):
    calc = evaluate_growth(counts, WINDOW["end_month"], rule)
    if calc["outcome"] != "completed_with_signals":
        raise IntegrityFailure("Incomplete months or the strict R001 trigger did not pass")
    if calc["baseline_counts"] + calc["scoring_counts"] != COUNTS:
        raise IntegrityFailure("Monthly counts differ. Review the release before reopening.")


def _archive(root, raw_root, artifact_root):
    from fraud_buster.playbook import verify as archive

    def load(stage, expected):
        path = root / "build_root" / f"{stage}-{archive.PROTOCOL}.json"
        manifest = validate_manifest(json.loads(path.read_bytes()))
        if (
            manifest["manifest_id"] != expected
            or manifest["state"] != "complete"
            or manifest["stage"] != stage
        ):
            raise IntegrityFailure("Unexpected archived campaign. Review the pinned manifests.")
        return manifest["payload"]

    cfg = load("protocol", archive.PROTOCOL)["config"]
    (hcpcs,) = (entry for entry in cfg["sources"] if entry["key"] == "hcpcs")
    if hcpcs["sha256"] != PUBLISHER:
        raise IntegrityFailure("Review the source. The February 9, 2026 release is required.")
    source = _source(raw_root, PUBLISHER, hcpcs["bytes"])
    parts = load("features", archive.FEATURE_ID)
    flags = archive.checked_files(root, parts["rule_candidates"], archive.PARTITIONS)
    monthly = archive.checked_files(root, parts["feature_partitions"], archive.PARTITIONS)
    with (
        TemporaryDirectory(prefix="episode-") as spill,
        duckdb.connect(config=dict(threads=2, memory_limit="1GB", temp_directory=spill)) as db,
    ):
        growth, preliminary = archive._episodes(db, flags)
        if (
            growth != archive.EXPECTED["growth"]
            or preliminary != archive.EXPECTED["preliminary_windows"]
        ):
            raise IntegrityFailure("Archived primary or preliminary episode population differs")
        db.read_parquet(monthly).create_view("monthly")
        biller, counts = _candidate(db)
    rule = resolve_rule("R001", dict(implementation_commit=cfg["transform_commit"]))
    _check_screen(counts, rule)
    coverage = dict(
        contract=CONTRACT,
        classification="historical",
        release=RELEASE,
        protocol=archive.PROTOCOL,
        features=archive.FEATURE_ID,
    )
    return _build(source, biller, rule, counts, coverage, artifact_root)


def _reconstruct(root, raw_root, artifact_root):
    try:
        bundle = _archive(Path(root), Path(raw_root), artifact_root)
        return bundle, exhibit(bundle)
    except IntegrityFailure as error:
        raise IntegrityFailure(f"Source review required. {error}") from None
    except (OSError, ValueError, KeyError, TypeError, duckdb.Error, pa.ArrowException):
        # Parser and query exceptions can contain private paths, provider IDs or source rows.
        raise IntegrityFailure(
            "Review the archive and release. A required input is missing or invalid."
        ) from None


def replay(root, raw_root):
    """Verify the original file and discard the temporary dossier after aggregation."""
    with TemporaryDirectory(prefix="episode-") as temp:
        _, result = _reconstruct(root, raw_root, Path(temp).resolve())
    return result


def existing_case(connection, person, bundle):
    """Serialize all creation paths for one episode, across operators and request keys."""
    episode = dict(contract=CONTRACT, classification=exhibit(bundle)["classification"])
    lock = canonical_id("episode_case", episode)
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", (int(lock[:15], 16),))
        cursor.execute(
            """
            SELECT c.payload, p.pinned FROM review_case c JOIN case_provider_pin p USING (case_id)
            WHERE p.dossier_id = c.original_response #>> '{provider_refs,0,dossier_id}'
              AND p.pinned #>> '{bundle,coverage,contract}' = %s
              AND p.pinned #>> '{bundle,coverage,classification}' = %s
            LIMIT 2 FOR UPDATE OF c
        """,
            (CONTRACT, episode["classification"]),
        )
        prior = cursor.fetchall()
    if not prior:
        return None
    case = prior[0]["payload"]
    authorize(person, case)
    pin = prior[0]["pinned"]
    if len(prior) != 1 or pin["bundle"] != bundle or pin not in case["provider_refs"]:
        raise IntegrityFailure("Episode pin differs. Review the existing case before proceeding.")
    return case


def open_episode(connection, actor, settings, root, raw_root):
    """Authorized operator intake. Neither the request body nor the archive supplies scopes."""
    from fraud_buster.cases.provider_cases import create_provider_case, register_provider_dossier

    person = principal(actor)
    review_role(person)
    person.require_scope(SCOPE)
    if Path(raw_root) not in {Path(p) for p in settings.get("provider_source_roots", [])}:
        raise Forbidden("Source root is outside the configured read roots")
    bundle, _ = _reconstruct(root, raw_root, settings["artifact_root"])
    with connection.transaction():
        register_provider_dossier(connection, actor, bundle, settings)
        created = create_provider_case(
            connection,
            actor,
            "episode:" + bundle["dossier_id"],
            dict(
                dossier_id=bundle["dossier_id"],
                title="97530 · Servicing IDs and released lines",
                unassigned=True,
            ),
        )
        return get_case(connection, created["case_id"], actor)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Archived campaign")
    parser.add_argument("--raw-root", required=True, type=Path, help="Original publisher files")
    args = parser.parse_args(argv)
    try:
        result = replay(args.root, args.raw_root)
    except IntegrityFailure as exc:
        parser.exit(1, f"Replay stopped. {exc}\n")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
