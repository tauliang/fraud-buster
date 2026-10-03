-- Metadata for the optional local profile; shared deployments do not mint demo identities.
CREATE TABLE local_receipt (
    receipt_key text PRIMARY KEY,
    config_hash text NOT NULL,
    payload jsonb NOT NULL,
    completed_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE local_worker_heartbeat (
    worker_id text PRIMARY KEY,
    observed_at timestamptz NOT NULL
);
