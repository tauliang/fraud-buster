-- Recovery ownership is separate from immutable accepted request inputs.
CREATE TABLE recovery_attempt (
 request_id uuid PRIMARY KEY REFERENCES analysis_request(request_id),
 attempt integer NOT NULL CHECK(attempt>=1), owner_token uuid NOT NULL,
 input_hash sha256 NOT NULL, run_key sha256 NOT NULL, execution_id uuid NOT NULL,
 lease_until timestamptz NOT NULL,
 state text NOT NULL CHECK(state IN ('active','abandoned','complete','failed','cancelled')),
 snapshot_id sha256 REFERENCES snapshot(snapshot_id)
);
CREATE TABLE staging_object (
 object_id sha256 PRIMARY KEY, run_id uuid NOT NULL REFERENCES pipeline_run(run_id),
 uri text NOT NULL UNIQUE, content_hash sha256 NOT NULL, bytes bigint NOT NULL CHECK(bytes>=0),
 created_at timestamptz NOT NULL DEFAULT now(), deleted_at timestamptz
);
CREATE TABLE retention_hold (
 content_hash sha256 PRIMARY KEY, reason text NOT NULL CHECK(length(trim(reason))>0)
);
