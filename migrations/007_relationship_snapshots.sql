CREATE TABLE relationship_snapshot (
    snapshot_id text PRIMARY KEY CHECK (snapshot_id ~ '^[0-9a-f]{64}$'),
    revision_id text NOT NULL REFERENCES dataset_revision(revision_id),
    scope jsonb NOT NULL CHECK (jsonb_typeof(scope)='object'),
    manifest_artifact jsonb NOT NULL,
    semantic_hash text NOT NULL CHECK (semantic_hash ~ '^[0-9a-f]{64}$'),
    source_observed date NOT NULL,
    reference_observed date NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX relationship_snapshot_revision ON relationship_snapshot(revision_id);
