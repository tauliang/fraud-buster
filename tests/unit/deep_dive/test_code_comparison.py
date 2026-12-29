"""Fixed-cohort comparisons and disclosure controls on an isolated publisher file."""

import hashlib
import json
from copy import deepcopy

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from integration.deep_fixtures.source import identifier

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.deep_dive import source
from fraud_buster.deep_dive.code_history import load_history
from fraud_buster.deep_dive.code_comparison import compare
from fraud_buster.detection.growth import month_index, month_name
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.evidence.provider import (
    _LOCATORS,
    _original_rows,
    build_provider_dossier,
)


def dataset(
    root, others=11, *, duplicate=False, pair=("A0001", "B0002"), start="2020-03"
):
    months = [month_name(month_index(start) + i) for i in range(9)]
    rows = []
    a, b = pair

    def add(biller, code, counts, loss=False):
        for i, n in enumerate(counts):
            rows.append(
                dict(
                    BILLING_PROVIDER_NPI_NUM=biller,
                    HCPCS_CODE=code,
                    CLAIM_FROM_MONTH=months[i],
                    TOTAL_CLAIM_LINES=n,
                    SERVICING_PROVIDER_NPI_NUM=None
                    if i >= 6 and loss
                    else identifier(99),
                )
            )

    rise = [20] * 6 + [110] * 3
    for code in pair:
        add(identifier(0), code, rise, True)
        for j in range(1, others + 1):
            # One more growth hit, one exact 4x tie and one failure on the 100-line floor.
            values = {1: rise, 2: [25] * 6 + [100] * 3, 3: [12] * 6 + [99] * 3}.get(
                j, [100] * 9
            )
            add(identifier(j), code, values, loss=j == 2)
    add(identifier(0), "C0003", [15] * 9)
    add(identifier(0), "D0004", [20] * 7, True)
    add(identifier(100), a, rise)
    add(identifier(101), a, rise)
    add(identifier(101), b, [0] + rise[1:])
    add("invalid", a, rise)
    if duplicate:
        rows.append(rows[-2])
    path = root / "input.parquet"
    pq.write_table(pa.Table.from_pylist(rows), path)
    pin = source._source(
        root, hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size
    ) | dict(uri=path.as_uri())
    subject = dict(npi=identifier(0), code=a, role="billing", program="Medicaid")
    scope = source.SCOPE | dict(cohort="example", revision_ids=[pin["revision_id"]])
    original = _original_rows(
        pin, subject, dict(start_month=months[0], end_month=months[-1])
    )
    bundle = build_provider_dossier(
        source=pin,
        scope=scope,
        subject=subject,
        end_month=months[-1],
        rule=resolve_rule("R001", dict(implementation_commit="d" * 40)),
        locators=[{k: r[k] for k in _LOCATORS} for r in original],
        monthly_counts=dict(zip(months, rise, strict=True)),
        coverage=dict(classification="synthetic"),
        artifact_root=root,
        hypothesis="Synthetic control",
        limitations=[],
    )
    return bundle, load_history(bundle)


@pytest.mark.parametrize(
    "pair,start", [(("A0001", "B0002"), "2020-03"), (("E0005", "F0006"), "2019-12")]
)
def test_fixed_cohort_and_index_exclusion(tmp_path, pair, start):
    bundle, history = dataset(tmp_path, pair=pair, start=start)
    result = compare(bundle, history, pair[1])
    assert compare(bundle, history, pair[1]) == result
    assert (
        result["published_codes"] == 4
        and result["complete_codes"] == 3
        and result["qualifying_growth_codes"] == 2
    )
    assert result["controls"] == dict(
        complete=1,
        full_surge=1,
        surge_lines=45,
        surge_usable=45,
        incomplete_codes=1,
        incomplete_surge_missing=20,
    )
    assert result["start_month"] == start and result["codes"] == list(pair)
    peers = result["peers"]
    assert not peers["suppressed"]
    assert peers["both_complete"] == 12 and peers["both_growth"] == 2
    assert (
        peers["both_full_before"] == 12
        and peers["both_full_before_then_missing_each_month"] == 2
        and peers["both_growth_and_change"] == 1
    )
    assert peers["excluded_invalid"] == 1 and peers["excluded_incomplete"] == 2
    comparison = compare(bundle, history, pair[1], exclude_index=True)
    assert comparison["comparison_id"] != result["comparison_id"]
    assert (
        comparison["peers"]["both_complete"] == 11
        and comparison["peers"]["both_growth"] == 1
    )
    assert comparison["peers"]["both_growth_and_change"] == 0
    assert comparison["index_included"] is False
    output = json.dumps(result)
    assert (
        str(tmp_path) not in output
        and identifier(1) not in output
        and identifier(0) not in output
    )


@pytest.mark.parametrize("n", [0, 10])
def test_no_subtraction_or_filter_bypass_when_cohort_is_small(tmp_path, n):
    b, h = dataset(tmp_path, n)
    for exclude in [True, False]:
        result = compare(b, h, "B0002", exclude_index=exclude)
        peers = result["peers"]
        assert peers["suppressed"] and all(
            v is None for k, v in peers.items() if k != "suppressed"
        )
    with pytest.raises(TypeError):
        compare(b, h, "B0002", month="2020-04")


def test_forged_revision_and_changed_history_are_rejected(tmp_path):
    b, h = dataset(tmp_path)
    modified = deepcopy(h)
    modified["revision_id"] = "f" * 64
    with pytest.raises(IntegrityFailure):
        compare(b, modified, "B0002")
    with pytest.raises(ValueError):
        compare(b, h, "unknown")
    with pytest.raises(ValueError):
        compare(b, h, "B0002", exclude_index=1)
    (tmp_path / "input.parquet").write_bytes(b"corrupt")
    with pytest.raises(IntegrityFailure):
        compare(b, h, "B0002")


def test_duplicate_peer_cells_block_comparison(tmp_path):
    b, h = dataset(tmp_path, duplicate=True)
    with pytest.raises(IntegrityFailure, match="peer"):
        compare(b, h, "B0002")


def test_tampered_coordinates_or_unauthorized_pair_cannot_be_exported(tmp_path):
    b, h = dataset(tmp_path)
    h["locators"].clear()
    with pytest.raises(IntegrityFailure, match="authorized"):
        compare(b, h, "B0002")


def test_incomplete_companion_does_not_claim_index_eligibility(tmp_path):
    b, h = dataset(tmp_path)
    comparison = compare(b, h, "D0004")
    assert not comparison["index_included"] and comparison["peers"]["suppressed"]
