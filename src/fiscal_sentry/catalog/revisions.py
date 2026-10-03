"""Register verified revisions without replacing their first provenance."""
import json
from pathlib import PurePosixPath
from typing import Annotated
from urllib.parse import unquote, urlsplit

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt, field_validator

from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id, canonical_json

Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, Field(min_length=1)]


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset_id: Text
    artifact_hash: Hash
    artifact_uri: Text
    observed_bytes: Annotated[StrictInt, Field(ge=0)]
    expected_bytes: Annotated[StrictInt, Field(ge=0)] | None
    format: Text
    release_label: Text
    schema_hash: Hash
    schema_version: Text
    mapping_version: Text
    manifest_uri: Text
    integrity_state: Text
    source_dates: dict[str, object]
    observed_at: AwareDatetime
    scope: dict[str, object]
    revision_id: Hash | None = None

    @field_validator("dataset_id", "format", "release_label", "schema_version", "mapping_version", "integrity_state")
    @classmethod
    def nonblank(cls, value):
        if value != value.strip() or not value:
            raise ValueError("Identifiers must be nonempty and trimmed")
        return value

    @field_validator("artifact_uri", "manifest_uri")
    @classmethod
    def pinned_local_uri(cls, value):
        parsed = urlsplit(value)
        path = PurePosixPath(unquote(parsed.path))
        if (parsed.scheme != "file" or parsed.netloc or parsed.query or parsed.fragment
                or not path.is_absolute() or ".." in path.parts
                or any(ord(char)<32 for char in value)):
            raise ValueError("A pinned absolute local file URI is required")
        return value


def register_revision(connection, payload: dict[str, object]) -> dict[str, object]:
    """Atomically return first provenance and append this release observation.

    The ingestion caller attests whole-file verification; unknown expected
    length remains null. This boundary checks the attestation and sizes, not
    source-transfer verification. Nested transactions preserve caller rollback.
    """
    model = Revision.model_validate(payload)
    if model.integrity_state != "verified" or (
            model.expected_bytes is not None and model.expected_bytes != model.observed_bytes):
        raise IntegrityFailure("Revision integrity has not been verified")
    identity = canonical_id("dataset_revision", {"dataset_id": model.dataset_id, "artifact_hash": model.artifact_hash})
    if model.revision_id is not None and model.revision_id != identity:
        raise ValueError("revision_id does not match dataset and artifact hash")
    artifact_id = canonical_id("artifact", {"content_hash": model.artifact_hash})
    provenance = json.loads(canonical_json(model.model_dump(exclude={"revision_id"})))
    provenance.update(revision_id=identity, artifact_id=artifact_id)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("""INSERT INTO artifact (artifact_id,content_hash,uri,bytes,format,completion_state)
            VALUES (%s,%s,%s,%s,%s,'complete') ON CONFLICT DO NOTHING""",
            (artifact_id,model.artifact_hash,model.artifact_uri,model.observed_bytes,model.format))
        cursor.execute("SELECT * FROM artifact WHERE content_hash=%s FOR SHARE", (model.artifact_hash,))
        artifact = cursor.fetchone()
        if (artifact is None or artifact["artifact_id"] != artifact_id
                or artifact["bytes"] != model.observed_bytes or artifact["format"] != model.format
                or artifact["completion_state"] != "complete"):
            raise IntegrityFailure("Existing artifact metadata does not match verified input")
        # The first registered, recoverable artifact location is authoritative.
        provenance["artifact_uri"] = artifact["uri"]
        cursor.execute("""INSERT INTO dataset_revision
            (revision_id,dataset_id,artifact_hash,artifact_id,release_label,schema_hash,integrity_state,manifest_uri,provenance)
            VALUES (%s,%s,%s,%s,%s,%s,'verified',%s,%s)
            ON CONFLICT DO NOTHING""",
            (identity,model.dataset_id,model.artifact_hash,artifact["artifact_id"],model.release_label,
             model.schema_hash,model.manifest_uri,Jsonb(provenance)))
        cursor.execute("SELECT provenance FROM dataset_revision WHERE dataset_id=%s AND artifact_hash=%s",
                       (model.dataset_id,model.artifact_hash))
        row = cursor.fetchone()
        if row is None:
            raise IntegrityFailure("Revision identity conflicts with existing provenance")
        registered = row["provenance"]
        cursor.execute("""INSERT INTO revision_observation (revision_id,release_label,observed_at,metadata)
            VALUES (%s,%s,%s,%s)""", (identity,model.release_label,model.observed_at,Jsonb(provenance)))
    return registered
