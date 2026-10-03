from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

import psycopg
from psycopg import sql
import pytest

from fiscal_sentry.catalog.revisions import register_revision
from fiscal_sentry.contracts.errors import IntegrityFailure


@pytest.fixture
def revision():
    return {"dataset_id": "synthetic-hcpcs", "artifact_hash": "a" * 64,
            "artifact_uri": "file:///fixtures/a.parquet", "observed_bytes": 128, "expected_bytes": 128,
            "format": "parquet", "release_label": "first", "schema_hash": "c" * 64,
            "schema_version": "1", "mapping_version": "1", "manifest_uri": "file:///fixtures/manifest.json",
            "integrity_state": "verified", "source_dates": {"release": "2020-01-01"},
            "observed_at": datetime(2020, 1, 2, tzinfo=timezone.utc),
            "scope": {"program": "Medicaid", "role": "billing", "snapshot": "synthetic-pinned"}}


def test_revision_identity_ignores_release_label(db, revision):
    first = register_revision(db, revision)
    second = register_revision(db, revision | {"release_label": "new label"})
    changed = register_revision(db, revision | {"artifact_hash": "b" * 64, "artifact_uri": "file:///fixtures/b.parquet"})
    assert second["revision_id"] == first["revision_id"]
    assert changed["revision_id"] != first["revision_id"]
    assert second["release_label"] == "first"
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 2
    assert db.execute("SELECT release_label FROM revision_observation ORDER BY observation_id").fetchall() == [("first",), ("new label",), ("first",)]


@pytest.mark.parametrize("key,value", [("dataset_id", ""), ("artifact_hash", "bad"), ("schema_hash", "bad"),
    ("observed_bytes", -1), ("expected_bytes", True), ("artifact_uri", "relative"),
    ("manifest_uri", "https://example.test/latest"), ("observed_at", datetime(2020, 1, 1)),
    ("source_dates", []), ("scope", []), ("mapping_version", ""), ("extra", "oops")])
def test_invalid_or_missing_input(db, revision, key, value):
    with pytest.raises(ValueError):
        register_revision(db, revision | {key: value})
    assert db.execute("SELECT count(*) FROM artifact").fetchone()[0] == 0


def test_missing_required_field(db, revision):
    del revision["artifact_hash"]
    with pytest.raises(ValueError):
        register_revision(db, revision)


@pytest.mark.parametrize("change", [{"integrity_state": "unverified"}, {"expected_bytes": 129}])
def test_unverified_registration_has_no_side_effect(db, revision, change):
    with pytest.raises(IntegrityFailure):
        register_revision(db, revision | change)
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 0


def test_scope_and_provenance(db, revision):
    original = deepcopy(revision)
    first = register_revision(db, revision)
    retry = register_revision(db, revision | {"schema_version": "2", "mapping_version": "2",
        "scope": {"program": "Medicare", "role": "servicing", "snapshot": "new"}})
    assert first == retry
    assert retry["scope"] == {"program": "Medicaid", "role": "billing", "snapshot": "synthetic-pinned"}
    assert retry["mapping_version"] == "1"
    assert revision == original
    other_dataset = register_revision(db, revision | {"dataset_id": "synthetic-ndc"})
    assert other_dataset["revision_id"] != first["revision_id"]
    observation = db.execute("SELECT metadata FROM revision_observation ORDER BY observation_id DESC LIMIT 1 OFFSET 1").fetchone()[0]
    assert observation["scope"]["role"] == "servicing"


def test_conflicting_artifact_metadata_rolls_back(db, revision):
    register_revision(db, revision)
    with pytest.raises(IntegrityFailure):
        register_revision(db, revision | {"observed_bytes": 129, "expected_bytes": 129})
    assert db.execute("SELECT count(*) FROM revision_observation").fetchone()[0] == 1


def test_existing_uri_cannot_be_reassigned_to_new_bytes(db, revision):
    register_revision(db, revision)
    with pytest.raises(IntegrityFailure):
        register_revision(db, revision | {"artifact_hash": "b" * 64})
    assert db.execute("SELECT count(*) FROM artifact").fetchone()[0] == 1


def test_outer_transaction_controls_commit(db, revision):
    with pytest.raises(RuntimeError):
        with db.transaction():
            register_revision(db, revision)
            raise RuntimeError("caller rollback")
    assert db.execute("SELECT count(*) FROM artifact").fetchone()[0] == 0


def test_concurrent_registration_has_one_revision(db, revision, postgres_url):
    schema = db.execute("SELECT current_schema()").fetchone()[0]
    def register(label):
        with psycopg.connect(postgres_url, autocommit=True) as connection:
            connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            return register_revision(connection, revision | {"release_label": label})["revision_id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(register, ["one", "two"]))
    assert ids[0] == ids[1]
    assert db.execute("SELECT count(*) FROM dataset_revision").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM revision_observation").fetchone()[0] == 2


def test_catalog_constraints_and_completed_immutability(db, revision):
    row = register_revision(db, revision)
    for query, args in [
        ("UPDATE dataset_revision SET release_label='tampered' WHERE revision_id=%s", (row["revision_id"],)),
        ("UPDATE artifact SET uri='file:///tampered'", ()),
        ("DELETE FROM artifact", ()),
        ("DELETE FROM revision_observation", ()),
        ("INSERT INTO snapshot_channel VALUES ('active', %s, 1)", ("d" * 64,)),
        ("INSERT INTO pipeline_run (run_id,fingerprint,attempt,resolved_inputs,stage,status) VALUES (%s,%s,0,'{}','start','queued')", (uuid4(), "d" * 64)),
    ]:
        with pytest.raises(psycopg.IntegrityError):
            with db.transaction():
                db.execute(query, args)
    with pytest.raises(psycopg.errors.UniqueViolation):
        with db.transaction():
            db.execute("INSERT INTO dataset_revision SELECT * FROM dataset_revision")


def test_snapshot_and_result_constraints(db, revision):
    row = register_revision(db, revision)
    sid = "d" * 64
    db.execute("INSERT INTO snapshot VALUES (%s,%s,%s,%s,'ready')", (sid, "e" * 64, "f" * 64, row["artifact_id"]))
    db.execute("INSERT INTO snapshot_channel VALUES ('active',%s,1)", (sid,))
    with pytest.raises(psycopg.IntegrityError):
        with db.transaction():
            db.execute("UPDATE snapshot SET state='failed'")
    with pytest.raises(psycopg.IntegrityError):
        with db.transaction():
            db.execute("UPDATE snapshot_channel SET generation=1")
    db.execute("UPDATE snapshot_channel SET generation=2")
    db.execute("INSERT INTO quality_result (snapshot_id,revision_id,check_version,scope_hash,result,metrics,rowset_uri) VALUES (%s,%s,'1',%s,'passed','{}','file:///rows')", (sid,row["revision_id"],"a"*64))
    db.execute("INSERT INTO capability_result (snapshot_id,cohort_hash,capability,status,policy_hash,reasons) VALUES (%s,%s,'counts','blocked',%s,'[\"unsupported\"]')", (sid,"a"*64,"b"*64))
    with pytest.raises(psycopg.errors.UniqueViolation):
        with db.transaction():
            db.execute("INSERT INTO capability_result (snapshot_id,cohort_hash,capability,status,policy_hash,reasons) SELECT snapshot_id,cohort_hash,capability,status,policy_hash,reasons FROM capability_result")
