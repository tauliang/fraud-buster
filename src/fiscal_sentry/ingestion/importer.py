"""Verify local Parquet in place before recording its immutable provenance."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import unquote, urlsplit

import pyarrow as pa
import pyarrow.parquet as pq

from fiscal_sentry.catalog.revisions import register_revision
from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.ingestion.contracts import Adapter, Source, file_hash, open_raw, validate_source_url
from fiscal_sentry.storage.artifacts import commit_artifact


def load_adapter(source: Source, settings: dict[str, object]) -> Adapter:
    packaged = Path(__file__).with_name("adapters")
    default = packaged if packaged.is_dir() else Path(__file__).resolve().parents[3] / "config" / "adapters"
    folder = Path(settings.get("adapter_root", default))
    adapter = Adapter.model_validate_json((folder / f"{source.key}.v{source.mapping_version}.json").read_bytes())
    if adapter.key != source.key:
        raise ValueError("Adapter key does not match source")
    return adapter


def import_local(source: dict[str, object], settings: dict[str, object], connection) -> dict[str, object]:
    """Return registered, integrity_failed, contract_blocked or source_unavailable.

    Only compact receipts are copied. Raw mounts must remain read-only and
    retained while referenced; repeat imports always reverify whole-file bytes.
    Database and publication errors propagate instead of reporting success.
    """
    spec = Source.model_validate(source)
    validate_source_url(spec.url)
    adapter = load_adapter(spec, settings)
    def failure(state, reason):
        return {"state": state, "registered": False, "reasons": [reason]}
    try:
        with open_raw(settings["raw_root"], spec.local_path) as (stream, path):
            before = os.fstat(stream.fileno())
            digest, size = file_hash(stream)
            if digest != spec.sha256 or (spec.size is not None and size != spec.size):
                return failure("integrity_failed", "Whole-source hash or byte count mismatch")
            try:
                parquet = pq.ParquetFile(stream)
                schema = parquet.schema_arrow
                names = schema.names
                if len(names) != len(set(names)):
                    return failure("contract_blocked", "Duplicate source column names")
                fields = {field.name: str(field.type) for field in schema}
                for name, column in adapter.required_columns.items():
                    if fields.get(name) != column.type:
                        return failure("contract_blocked", f"Required column {name} is missing or has an unsupported type")
                for name in fields.keys() - adapter.required_columns.keys():
                    if adapter.allowed_additive_columns.get(name) != fields[name]:
                        return failure("contract_blocked", f"Unreviewed additive column {name}")
                rows = parquet.metadata.num_rows
            except (pa.ArrowInvalid, pa.ArrowIOError):
                return failure("contract_blocked", "Unreadable Parquet source")
            after = os.fstat(stream.fileno())
            if (before.st_size,before.st_mtime_ns,before.st_ctime_ns) != (after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                return failure("integrity_failed", "Source changed during verification")
    except OSError:
        return failure("source_unavailable", "Source cannot be read safely under the configured root")
    source_dates = {"release": spec.release} | spec.source_dates
    # Publisher extract/coverage dates describe only the adapter's pinned release.
    if spec.release == adapter.pinned_release:
        source_dates = adapter.source_dates | source_dates
    receipt = {"contract_version": 1, "source": spec.model_dump(), "source_dates": source_dates,
               "mapping": adapter.model_dump(), "schema": fields, "observed_sha256": digest,
               "observed_bytes": size, "rows": rows}
    build = settings["build_root"]
    if not isinstance(build, Path) or not build.is_absolute() or not build.is_dir():
        raise ValueError("Build root must be an existing absolute directory")
    with tempfile.NamedTemporaryFile(dir=build, suffix=".json", delete=False) as temporary:
        temporary.write(canonical_json(receipt))
        staged = Path(temporary.name)
    try:
        published = commit_artifact(staged, settings["artifact_root"], canonical_id_hash(receipt))
    finally:
        staged.unlink()
    registered = register_revision(connection, {
        "dataset_id": adapter.dataset_id, "artifact_hash": digest, "artifact_uri": path.as_uri(),
        "observed_bytes": size, "expected_bytes": spec.size, "format": "parquet", "release_label": spec.release,
        "schema_hash": canonical_id("source_schema", fields), "schema_version": adapter.schema_version,
        "mapping_version": adapter.mapping_version, "manifest_uri": published["uri"], "integrity_state": "verified",
        "source_dates": source_dates, "observed_at": datetime.now(timezone.utc),
        "scope": spec.scope or {"program": adapter.program}})
    return {"state": "registered", "registered": True, "revision": registered, "rows": rows,
            "observed_sha256": digest, "observed_bytes": size,
            "receipt_path": unquote(urlsplit(published["uri"]).path)}


def canonical_id_hash(receipt):
    """Hash receipt bytes, distinct from a typed content identity envelope."""
    import hashlib
    return hashlib.sha256(canonical_json(receipt)).hexdigest()
