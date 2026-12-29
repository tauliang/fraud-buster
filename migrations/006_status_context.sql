-- Supplemental immutable R002 context cannot replace R001 signal/case evidence.
CREATE TABLE status_context (
    exhibit_id text PRIMARY KEY CHECK (exhibit_id ~ '^[0-9a-f]{64}$'),
    snapshot_id text NOT NULL REFERENCES snapshot(snapshot_id),
    subject_npi text NOT NULL,
    month text NOT NULL CHECK (month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
    reference_scopes jsonb NOT NULL CHECK (jsonb_typeof(reference_scopes)='array'),
    envelope jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX status_context_snapshot ON status_context(snapshot_id,subject_npi,month,exhibit_id);
