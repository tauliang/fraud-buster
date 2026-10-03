-- Apply once, transactionally, in the application's schema. Never cascade provenance deletion.
CREATE DOMAIN sha256 AS text CHECK (VALUE ~ '^[0-9a-f]{64}$');

CREATE TABLE artifact (
    artifact_id sha256 PRIMARY KEY,
    content_hash sha256 NOT NULL UNIQUE,
    uri text NOT NULL UNIQUE CHECK (length(uri) > 0),
    bytes bigint NOT NULL CHECK (bytes >= 0),
    format text NOT NULL CHECK (length(format) > 0),
    completion_state text NOT NULL CHECK (completion_state IN ('building','complete','failed'))
);
CREATE TABLE dataset_revision (
    revision_id sha256 PRIMARY KEY,
    dataset_id text NOT NULL CHECK (length(dataset_id) > 0),
    artifact_hash sha256 NOT NULL REFERENCES artifact(content_hash),
    artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id),
    release_label text NOT NULL,
    schema_hash sha256 NOT NULL,
    integrity_state text NOT NULL CHECK (integrity_state = 'verified'),
    manifest_uri text NOT NULL CHECK (length(manifest_uri) > 0),
    provenance jsonb NOT NULL CHECK (jsonb_typeof(provenance) = 'object'),
    UNIQUE (dataset_id, artifact_hash)
);
CREATE TABLE revision_observation (
    observation_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revision_id sha256 NOT NULL REFERENCES dataset_revision(revision_id),
    release_label text NOT NULL,
    observed_at timestamptz NOT NULL,
    metadata jsonb NOT NULL CHECK (jsonb_typeof(metadata) = 'object')
);
CREATE INDEX revision_observation_revision ON revision_observation(revision_id, observed_at);
CREATE TABLE pipeline_run (
    run_id uuid PRIMARY KEY,
    fingerprint sha256 NOT NULL,
    attempt integer NOT NULL CHECK (attempt >= 1),
    resolved_inputs jsonb NOT NULL CHECK (jsonb_typeof(resolved_inputs) = 'object'),
    stage text NOT NULL,
    status text NOT NULL CHECK (status IN ('queued','running','complete','failed','cancelled')),
    requested_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz,
    error_code text,
    UNIQUE(fingerprint,attempt)
);
CREATE INDEX pipeline_run_queue ON pipeline_run(status,requested_at);
CREATE TABLE snapshot (
    snapshot_id sha256 PRIMARY KEY,
    fingerprint sha256 NOT NULL,
    manifest_hash sha256,
    artifact_id sha256 REFERENCES artifact(artifact_id),
    state text NOT NULL CHECK (state IN ('building','ready','failed')),
    CHECK (state <> 'ready' OR (manifest_hash IS NOT NULL AND artifact_id IS NOT NULL))
);
CREATE UNIQUE INDEX snapshot_ready_fingerprint ON snapshot(fingerprint) WHERE state='ready';
CREATE TABLE snapshot_channel (
    channel_name text PRIMARY KEY CHECK (length(channel_name)>0),
    snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
    generation bigint NOT NULL CHECK (generation >= 1)
);
CREATE TABLE quality_result (
    quality_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id sha256 REFERENCES snapshot(snapshot_id),
    revision_id sha256 NOT NULL REFERENCES dataset_revision(revision_id),
    check_version text NOT NULL CHECK (length(check_version)>0),
    scope_hash sha256 NOT NULL,
    result text NOT NULL CHECK (result IN ('passed','failed','not_evaluated')),
    metrics jsonb NOT NULL CHECK (jsonb_typeof(metrics)='object'),
    rowset_uri text,
    UNIQUE(scope_hash,check_version,revision_id)
);
CREATE INDEX quality_result_outcome ON quality_result(result);
CREATE TABLE capability_result (
    capability_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
    cohort_hash sha256 NOT NULL,
    capability text NOT NULL CHECK (length(capability)>0),
    status text NOT NULL CHECK (status IN ('available','exploratory','blocked')),
    policy_hash sha256 NOT NULL,
    reasons jsonb NOT NULL CHECK (jsonb_typeof(reasons)='array'),
    UNIQUE(snapshot_id,cohort_hash,capability,policy_hash)
);

CREATE FUNCTION reject_provenance_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Published provenance is immutable' USING ERRCODE='23514';
END $$;
CREATE TRIGGER revision_immutable BEFORE UPDATE OR DELETE ON dataset_revision
FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER observation_immutable BEFORE UPDATE OR DELETE ON revision_observation
FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER quality_immutable BEFORE UPDATE OR DELETE ON quality_result
FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER capability_immutable BEFORE UPDATE OR DELETE ON capability_result
FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();

CREATE FUNCTION guard_complete_artifact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.completion_state='complete' THEN
        RAISE EXCEPTION 'Complete artifact is immutable' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER artifact_immutable BEFORE UPDATE OR DELETE ON artifact
FOR EACH ROW EXECUTE FUNCTION guard_complete_artifact();

CREATE FUNCTION guard_revision_artifact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM artifact WHERE artifact_id=NEW.artifact_id
                   AND content_hash=NEW.artifact_hash AND completion_state='complete') THEN
        RAISE EXCEPTION 'Revision requires a matching complete artifact' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER revision_complete BEFORE INSERT ON dataset_revision
FOR EACH ROW EXECUTE FUNCTION guard_revision_artifact();

CREATE FUNCTION guard_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP <> 'INSERT' AND OLD.state='ready' THEN
        RAISE EXCEPTION 'Ready snapshot is immutable' USING ERRCODE='23514';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    IF NEW.state='ready' AND NOT EXISTS
        (SELECT 1 FROM artifact WHERE artifact_id=NEW.artifact_id AND completion_state='complete') THEN
        RAISE EXCEPTION 'Ready snapshot requires a complete artifact' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER snapshot_integrity BEFORE INSERT OR UPDATE OR DELETE ON snapshot
FOR EACH ROW EXECUTE FUNCTION guard_snapshot();

CREATE FUNCTION guard_channel() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='UPDATE' AND NEW.generation <> OLD.generation + 1 THEN
        RAISE EXCEPTION 'Channel generation must advance by one' USING ERRCODE='23514';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM snapshot WHERE snapshot_id=NEW.snapshot_id AND state='ready') THEN
        RAISE EXCEPTION 'Channel requires a ready snapshot' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER channel_integrity BEFORE INSERT OR UPDATE ON snapshot_channel
FOR EACH ROW EXECUTE FUNCTION guard_channel();
