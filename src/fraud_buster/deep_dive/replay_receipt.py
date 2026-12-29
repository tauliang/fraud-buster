"""Verify the archived 97530 selection and publish only the historical pair's aggregates."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.deep_dive import code_comparison, code_history, related_codes, source


def _count(value):
    if type(value) is not int or not 0 <= value < 10**9:
        raise IntegrityFailure("Invalid or withheld aggregate")
    return value


def _period(rows):
    return {
        name: sum(_count(row[name]) for row in rows)
        for name in ("released_lines", "identified_lines", "missing_id_lines", "invalid_lines")
    }


def _series(history, pair, code):
    rows = history["codes"][code]
    attribution = pair["attribution"][code]
    growth = pair["growth"][code]
    if (
        len(rows) != 15
        or rows[-1]["month"] != "2023-08"
        or attribution["first_loss"] != "2022-12"
        or attribution["first_recovery"] != "2023-08"
        or attribution["recovery"] != "partial"
        or not growth["qualified"]
    ):
        raise IntegrityFailure("Unexpected historical growth or follow-up")
    return dict(
        baseline_median=growth["baseline_median"],
        baseline=_period(rows[:6]),
        scoring=_period(rows[6:9]),
        march_through_july=_period(rows[9:14]),
        august=_period(rows[14:]),
    )


def _receipt(bundle, proof):
    if (
        proof["classification"] != "historical"
        or proof["source_sha256"] != source.PUBLISHER
        or proof["release"] != source.RELEASE
    ):
        raise IntegrityFailure("Historical release required")
    history = code_history.load_history(bundle)
    pairs = related_codes.discover(history, bundle["rule"])
    if (
        history["anchor"] != source.CODE
        or len(pairs) != 1
        or pairs[0]["companion"] != "97110"
        or pairs[0]["onset"] != "2022-12"
    ):
        raise IntegrityFailure("Historical companion was not uniquely rediscovered")
    pair = pairs[0]
    report = code_comparison.compare(bundle, history, pair["companion"])
    if (
        report["classification"] != "historical"
        or report["source_sha256"] != source.PUBLISHER
        or report["rule_version"] != "1"
        or not report["index_included"]
        or report["peers"]["suppressed"]
    ):
        raise IntegrityFailure("Historical comparison unavailable")
    series = {code: _series(history, pair, code) for code in (source.CODE, pair["companion"])}
    totals = {
        field: sum(item["scoring"][field] for item in series.values())
        for field in ("released_lines", "missing_id_lines")
    }
    return dict(
        contract_version=1,
        classification=proof["classification"],
        release=proof["release"],
        rule="R001",
        rule_version=report["rule_version"],
        baseline_start=source.WINDOW["start_month"],
        onset=pair["onset"],
        window_end=source.WINDOW["end_month"],
        codes=series,
        joint_scoring=totals,
        other_codes={
            key: _count(report["controls"][key])
            for key in (
                "complete",
                "full_surge",
                "surge_lines",
                "surge_usable",
                "incomplete_codes",
                "incomplete_surge_missing",
            )
        },
        billers_including_index={
            key: _count(report["peers"][key])
            for key in (
                "both_complete",
                "both_growth",
                "both_full_before",
                "both_full_before_then_missing_each_month",
                "both_growth_and_change",
                "excluded_invalid",
                "excluded_incomplete",
            )
        },
        limitation="Retrospective, exploratory comparison of published lines. "
        "The lead remains unresolved. No fraud probability or payment action follows.",
    )


def replay(root, raw_root):
    """Use the same verified source, discovery and comparison as the recording server."""
    with TemporaryDirectory(prefix="pair-replay-") as tmp:
        bundle, proof = source._reconstruct(root, raw_root, Path(tmp).resolve())
        return _receipt(bundle, proof)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="Saved campaign")
    parser.add_argument("--raw-root", required=True, type=Path, help="Original HCPCS release")
    args = parser.parse_args(argv)
    try:
        result = replay(args.root.resolve(strict=True), args.raw_root.resolve(strict=True))
        text = json.dumps(result, allow_nan=False, sort_keys=True, indent=2)
    except Exception:
        # Source, SQL and filesystem errors may contain private paths or raw values.
        parser.exit(1, "Replay stopped. Verify the campaign, release and comparison.\n")
    print(text)


if __name__ == "__main__":
    main()
