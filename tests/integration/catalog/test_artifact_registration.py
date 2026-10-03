"""The catalog pins a physically published synthetic artifact."""
from datetime import datetime, timezone
import hashlib

from fiscal_sentry.catalog.revisions import register_revision
from fiscal_sentry.storage.artifacts import commit_artifact, verify_artifact


def test_published_artifact_keeps_catalog_provenance_after_source_changes(db, tmp_path):
    staged = tmp_path / "source.bin"
    staged.write_bytes(b"fixture version one")
    root = tmp_path / "publication"
    root.mkdir()
    manifest = commit_artifact(staged, root, hashlib.sha256(b"fixture version one").hexdigest())
    revision = register_revision(db, {
        "dataset_id": "synthetic", "artifact_hash": manifest["sha256"], "artifact_uri": manifest["uri"],
        "observed_bytes": manifest["bytes"], "expected_bytes": manifest["bytes"], "format": "binary",
        "release_label": "version one", "schema_hash": "c" * 64, "schema_version": "1", "mapping_version": "1",
        "manifest_uri": (root / "fixture-manifest.json").as_uri(), "integrity_state": "verified",
        "observed_at": datetime(2020, 1, 1, tzinfo=timezone.utc), "source_dates": {},
        "scope": {"program": "Medicaid", "role": "billing", "snapshot": "first"}})
    staged.write_bytes(b"fixture version two")
    assert verify_artifact(manifest)
    assert revision["artifact_uri"] == manifest["uri"]
    assert revision["observed_bytes"] == 19
    assert db.execute("SELECT uri FROM artifact WHERE artifact_id=%s", (revision["artifact_id"],)).fetchone()[0] == manifest["uri"]
