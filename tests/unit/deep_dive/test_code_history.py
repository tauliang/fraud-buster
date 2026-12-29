"""Synthetic, physically indexed publisher records with no external data access."""

import hashlib
import json
from copy import deepcopy

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from integration.deep_fixtures.source import identifier, write_source

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.deep_dive import code_history, source
from fraud_buster.detection.registry import resolve_rule


def dossier(root, *, reverse=False, duplicate=False, bad_type=False):
    pinned, counts = write_source(root)
    file = root / "medicaid-provider-spending.parquet"
    rows = pq.read_table(file).to_pylist()
    changes = [
        ("2022-06", identifier(1), 21),
        ("2022-06", None, 5),
        ("2022-06", "invalid", 2),
        ("2022-07", None, 0),
        ("2022-09", None, 23),
        ("2023-03", identifier(1), 24),
    ]
    if duplicate:
        changes.append(changes[0])
    base = rows[0] | dict(HCPCS_CODE="97110")
    for month, value, lines in changes:
        rows.append(
            base
            | dict(
                CLAIM_FROM_MONTH=month,
                SERVICING_PROVIDER_NPI_NUM=value,
                TOTAL_CLAIM_LINES=lines,
            )
        )
    rows.extend(
        [
            base | dict(HCPCS_CODE="future", CLAIM_FROM_MONTH="2023-03"),
            base | dict(BILLING_PROVIDER_NPI_NUM=identifier(3)),
        ]
    )
    if reverse:
        rows.reverse()
    table = pa.Table.from_pylist(rows)
    if bad_type:
        table = table.set_column(
            table.schema.get_field_index("TOTAL_CLAIM_LINES"),
            "TOTAL_CLAIM_LINES",
            table.column("TOTAL_CLAIM_LINES").cast(pa.int32()),
        )
    pq.write_table(table, file, row_group_size=4)
    pinned = source._source(
        root, hashlib.sha256(file.read_bytes()).hexdigest(), file.stat().st_size
    )
    return source._build(
        pinned,
        identifier(0),
        resolve_rule("R001", dict(implementation_commit="a" * 40)),
        counts,
        dict(contract=source.CONTRACT, classification="synthetic"),
        root,
    )


def test_history_is_read_only_repeatable_and_traceable(tmp_path):
    bundle = dossier(tmp_path)
    original = deepcopy(bundle)
    hist = code_history.load_history(bundle)
    assert original == bundle and code_history.load_history(bundle) == hist
    assert set(hist["codes"]) == {"97530", "97110"}
    rows = hist["codes"]["97110"]
    assert len(rows) == 15
    assert (
        rows[0]["released_lines"],
        rows[0]["identified_lines"],
        rows[0]["missing_id_lines"],
        rows[0]["invalid_lines"],
    ) == (28, 21, 5, 2)
    assert rows[0]["coverage"] == 0.75
    assert rows[1]["released_lines"] == 0 and rows[1]["coverage"] is None
    assert (
        rows[2]["released_lines"]
        is rows[2]["identified_lines"]
        is rows[2]["coverage"]
        is None
    )
    assert rows[3]["coverage"] == 0
    assert rows[9]["follow_up"] and rows[9]["released_lines"] == 24
    assert not any(r["follow_up"] for r in rows[:9])
    coords = hist["locators"]["97110"]["2022-06"]
    assert [x["physical_ordinal"] for x in coords] == [12, 13, 14]
    assert all(x["row_group"] == 3 for x in coords)
    assert [x["row_in_group"] for x in coords] == [0, 1, 2]
    receipt = code_history.receipt(hist, ["97530", "97110"])
    encoded = json.dumps(receipt)
    assert not any(
        v in encoded
        for v in (
            str(tmp_path),
            identifier(0),
            identifier(1),
            "row_group",
            "physical_ordinal",
            "locators",
        )
    )
    assert receipt["codes"]["97530"]["baseline_median"] == 78.5
    assert receipt["codes"]["97110"]["baseline_median"] is None
    short = code_history.load_history(bundle, follow_months=0)
    assert (
        short["codes"]["97110"] == rows[:9]
        and short["history_id"] != hist["history_id"]
    )


def test_order_changes_only_provenance(tmp_path):
    first = code_history.load_history(dossier(tmp_path))
    another = tmp_path / "reverse"
    another.mkdir()
    second = code_history.load_history(dossier(another, reverse=True))
    assert first["history_id"] != second["history_id"]
    for code in first["codes"]:
        for x, y in zip(first["codes"][code], second["codes"][code], strict=True):
            assert {k: v for k, v in x.items() if k != "source_digest"} == {
                k: v for k, v in y.items() if k != "source_digest"
            }


def test_changed_release_cannot_pass_with_same_length(tmp_path):
    bundle = dossier(tmp_path)
    original = tmp_path / "medicaid-provider-spending.parquet"
    original.write_bytes(b"a" + original.read_bytes()[1:])
    with pytest.raises(IntegrityFailure, match="digest"):
        code_history.load_history(bundle)


@pytest.mark.parametrize("setting", ["duplicate", "bad_type"])
def test_bad_grain_or_schema(tmp_path, setting):
    with pytest.raises(IntegrityFailure):
        code_history.load_history(dossier(tmp_path, **{setting: True}))


def test_modified_case_and_out_of_bounds(tmp_path):
    bundle = dossier(tmp_path)
    with pytest.raises(ValueError):
        code_history.load_history(bundle, follow_months=-1)
    bundle["subject"]["npi"] = identifier(4)
    with pytest.raises(IntegrityFailure):
        code_history.load_history(bundle)


def test_replay_respects_original_selection(tmp_path, monkeypatch):
    bundle = dossier(tmp_path)
    monkeypatch.setattr(source, "_reconstruct", lambda *a: (bundle, {}))
    receipt = code_history.replay(tmp_path, tmp_path)
    assert receipt["classification"] == "synthetic" and set(receipt["codes"]) == {
        "97530",
        "97110",
    }
    (tmp_path / "medicaid-provider-spending.parquet").unlink()
    with pytest.raises(IntegrityFailure) as error:
        code_history.replay(tmp_path, tmp_path)
    assert str(tmp_path) not in str(error.value)


def test_different_or_missing_locator_in_frozen_rows(tmp_path):
    bundle = dossier(tmp_path)
    pin = bundle["source"]
    frozen = pq.read_table(code_history.artifact_path(bundle["row_map"])).to_pylist()
    for altered in [
        frozen[:-1],
        frozen + [frozen[0]],
        [frozen[0] | {"servicing_npi": identifier(5)}] + frozen[1:],
    ]:
        with pytest.raises(IntegrityFailure, match="anchor"):
            code_history._read(
                pin, bundle["subject"], "2022-06", "2023-02", "2023-02", iter(altered)
            )
