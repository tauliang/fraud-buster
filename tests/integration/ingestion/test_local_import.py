from datetime import date
import hashlib
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fiscal_sentry.ingestion.importer import import_local

SCHEMAS = {
    "hcpcs": [("BILLING_PROVIDER_NPI_NUM", pa.string()), ("SERVICING_PROVIDER_NPI_NUM", pa.string()),
              ("HCPCS_CODE", pa.string()), ("CLAIM_FROM_MONTH", pa.string()), ("TOTAL_PATIENTS", pa.int64()),
              ("TOTAL_CLAIM_LINES", pa.int64()), ("TOTAL_PAID", pa.float64())],
    "ndc": [("BILLING_PROVIDER_NPI_NUM", pa.string()), ("PRESCRIBING_PROVIDER_NPI_NUM", pa.string()),
            ("NATIONAL_DRUG_CODE", pa.string()), ("CLAIM_FROM_MONTH", pa.string()), ("TOTAL_UNIQUE_BENEFICIARIES", pa.int64()),
            ("TOTAL_CLAIM_LINES", pa.int64()), ("TOTAL_PAID", pa.float64())],
    "enrollment": [("NPI", pa.string()), ("STATE_CD", pa.string()), ("ENRL_START_DT", pa.date32()),
                   ("ENRL_END_DT", pa.date32()), ("ENRL_STATUS_CD", pa.string()), ("ENRL_STATUS_DESC", pa.string()),
                   ("ENRL_PLAN_CD", pa.string()), ("ENRL_PLAN_DESC", pa.string()), ("PRVDR_TYPE", pa.string()), ("PRVDR_TYPE_DESC", pa.string())],
    "revoked": [(name, pa.string()) for name in ["ENRLMT_ID", "NPI", "FIRST_NAME", "MDL_NAME", "LAST_NAME", "ORG_NAME", "MULTIPLE_NPI_FLAG", "STATE_CD", "PROVIDER_TYPE_DESC", "REVOCATION_RSN"]]
               + [("REVOCATION_EFCTV_DT", pa.date32()), ("REENROLLMENT_BAR_EXPRTN_DT", pa.date32())],
}


@pytest.fixture
def source_factory(tmp_path):
    settings = {}
    for key in ("raw_root", "build_root", "artifact_root"):
        settings[key] = tmp_path / key
        settings[key].mkdir()
    def make(key="hcpcs", transform=None):
        arrays = {}
        for name, dtype in SCHEMAS[key]:
            value = date(2020, 1, 1) if pa.types.is_date(dtype) else (12 if pa.types.is_integer(dtype) else 1.0 if pa.types.is_floating(dtype) else "fixture")
            arrays[name] = pa.array([value, value], type=dtype)
        table = pa.table(arrays)
        if transform:
            table = transform(table)
        path = settings["raw_root"] / f"{key}.parquet"
        pq.write_table(table, path, row_group_size=1)
        source = {"key": key, "release": "2020-01-02", "name": path.name, "format": "parquet",
                  "url": "https://stopendataprod.blob.core.windows.net/fixtures/2020-01-02/" + path.name,
                  "checksum": "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(),
                  "size": path.stat().st_size, "local_path": path.name,
                  "scope": {"program": "Medicaid", "role": "billing", "snapshot": "fixture-pinned"}}
        return source, settings, path
    return make


def test_local_import_blocks_renamed_required_column(db, source_factory):
    def rename(table):
        names = table.column_names.copy()
        names[names.index("HCPCS_CODE")] = "RENAMED_CODE"
        return table.rename_columns(names)
    source, settings, _ = source_factory(transform=rename)
    result = import_local(source, settings, db)
    assert result["state"] == "contract_blocked"
    assert result["registered"] is False
    assert "HCPCS_CODE" in result["reasons"][0]
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 0


@pytest.mark.parametrize("key", list(SCHEMAS))
def test_matched_source_is_registered_without_raw_copy(db, source_factory, key):
    source, settings, path = source_factory(key)
    before = path.stat()
    result = import_local(source, settings, db)
    assert result["registered"] is True
    assert result["state"] == "registered"
    assert result["observed_sha256"] == source["checksum"][7:]
    assert result["rows"] == 2
    assert result["revision"]["artifact_uri"] == path.as_uri()
    assert result["revision"]["mapping_version"] == "1"
    assert path.stat().st_mtime_ns == before.st_mtime_ns
    assert list(settings["raw_root"].iterdir()) == [path]
    receipt = json.loads(Path(result["receipt_path"]).read_text())
    assert receipt["source_dates"]["release"] == "2020-01-02"
    assert receipt["mapping"]["contract_version"] == 1
    assert receipt["observed_bytes"] == source["size"]


def test_repeated_import_reuses_revision_and_preserves_raw_bytes(db, source_factory):
    source, settings, path = source_factory()
    original = path.read_bytes()
    first = import_local(source, settings, db)
    second = import_local(source, settings, db)
    assert first["revision"]["revision_id"] == second["revision"]["revision_id"]
    assert first["receipt_path"] == second["receipt_path"]
    assert path.read_bytes() == original
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 1


@pytest.mark.parametrize("change", [{"checksum": "sha256:" + "a"*64}, {"size": 1}])
def test_corrupt_bytes_are_not_registered(db, source_factory, change):
    source, settings, _ = source_factory()
    result = import_local(source | change, settings, db)
    assert result["state"] == "integrity_failed"
    assert result["registered"] is False
    assert db.execute("SELECT count(*) FROM artifact").fetchone()[0] == 0


@pytest.mark.parametrize("change", [{"key": "unknown"}, {"local_path": "../escape"}, {"size": -1},
    {"checksum": "bad"}, {"release": "invalid"}, {"format": "csv"}])
def test_invalid_or_missing_input(db, source_factory, change):
    source, settings, _ = source_factory()
    with pytest.raises(ValueError):
        import_local(source | change, settings, db)


def test_missing_and_symlinked_source_fail_visibly(db, source_factory, tmp_path):
    source, settings, path = source_factory()
    original = tmp_path / "outside.parquet"
    path.rename(original)
    missing = import_local(source, settings, db)
    assert missing["state"] == "source_unavailable"
    path.symlink_to(original)
    assert import_local(source, settings, db)["registered"] is False
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 0


@pytest.mark.parametrize("transform", [
    lambda table: table.drop(["HCPCS_CODE"]),
    lambda table: table.set_column(4, "TOTAL_PATIENTS", pa.array([1.5,2.5])),
    lambda table: table.append_column("UNKNOWN_ADDITION", pa.array([1,2])),
])
def test_missing_wrong_type_or_unknown_additive_column_blocks(db, source_factory, transform):
    source, settings, _ = source_factory(transform=transform)
    assert import_local(source, settings, db)["state"] == "contract_blocked"


def test_scope_and_provenance(db, source_factory):
    source, settings, _ = source_factory()
    result = import_local(source, settings, db)
    revision = result["revision"]
    assert revision["scope"] == {"program": "Medicaid", "role": "billing", "snapshot": "fixture-pinned"}
    assert revision["source_dates"]["release"] == "2020-01-02"
    assert revision["artifact_hash"] == source["checksum"][7:]
    assert revision["schema_hash"] != revision["artifact_hash"]


def test_unreadable_parquet_never_registers(db, source_factory):
    source, settings, path = source_factory()
    path.write_bytes(b"not parquet")
    source.update(size=11, checksum="sha256:"+hashlib.sha256(b"not parquet").hexdigest())
    assert import_local(source, settings, db)["state"] == "contract_blocked"
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 0


@pytest.mark.parametrize("url", ["http://stopendataprod.blob.core.windows.net/a", "https://evil.example/a",
    "https://stopendataprod.blob.core.windows.net.evil.example/a", "https://user:secret@stopendataprod.blob.core.windows.net/a",
    "https://stopendataprod.blob.core.windows.net:99999/a", "https://stopendataprod.blob.core.windows.net/a\n"])
def test_unofficial_source_is_rejected_before_registration(db, source_factory, url):
    source, settings, _ = source_factory()
    with pytest.raises(ValueError):
        import_local(source | {"url": url}, settings, db)
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 0
