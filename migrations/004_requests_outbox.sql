-- Forward-only durable submission; no cascade from immutable snapshots/evidence.
CREATE TABLE analysis_request (
    request_id uuid PRIMARY KEY,
    principal_id text NOT NULL CHECK (length(principal_id)>0),
    endpoint text NOT NULL CHECK (endpoint IN ('analysis','query')),
    idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 1 AND 128),
    body_hash sha256 NOT NULL,
    body jsonb NOT NULL CHECK (jsonb_typeof(body)='object'),
    resolved jsonb NOT NULL CHECK (jsonb_typeof(resolved)='object'),
    scope jsonb NOT NULL CHECK (jsonb_typeof(scope)='object'),
    original_response jsonb NOT NULL CHECK (jsonb_typeof(original_response)='object'),
    status text NOT NULL CHECK (status IN ('queued','dispatched','running','complete','partial','failed','blocked','cancelled')),
    stage text NOT NULL,
    cancel_requested boolean NOT NULL DEFAULT false,
    error_code text,
    execution_id text,
    requested_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz,
    UNIQUE(principal_id,endpoint,idempotency_key)
);
CREATE INDEX request_owner ON analysis_request(principal_id,requested_at);
CREATE TABLE request_outbox (
    request_id uuid PRIMARY KEY REFERENCES analysis_request(request_id),
    kind text NOT NULL CHECK (kind IN ('analysis','query')),
    run_key sha256 NOT NULL UNIQUE,
    status text NOT NULL CHECK (status IN ('pending','leased','acked','cancelled')),
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts>=0),
    lease_token uuid,
    lease_until timestamptz,
    error_code text,
    CHECK ((status='leased' AND lease_token IS NOT NULL AND lease_until IS NOT NULL)
        OR status<>'leased')
);
CREATE INDEX outbox_dispatch ON request_outbox(kind,status,lease_until);
CREATE TABLE query_job (
    request_id uuid PRIMARY KEY REFERENCES analysis_request(request_id),
    snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
    template_id text NOT NULL CHECK (template_id IN ('provider_history_detail','contributing_cells','relationship_neighborhood')),
    template_version text NOT NULL,
    status text NOT NULL CHECK (status IN ('queued','running','complete','partial','failed','cancelled')),
    lease_token uuid,
    lease_until timestamptz,
    result_artifact_id sha256 REFERENCES artifact(artifact_id),
    result_manifest jsonb,
    rows bigint CHECK (rows>=0),
    bytes bigint CHECK (bytes BETWEEN 0 AND 104857600),
    truncated boolean,
    limits jsonb,
    error_code text,
    CHECK ((status IN ('complete','partial') AND result_artifact_id IS NOT NULL AND result_manifest IS NOT NULL
        AND rows IS NOT NULL AND bytes IS NOT NULL AND truncated IS NOT NULL AND limits IS NOT NULL)
        OR (status NOT IN ('complete','partial') AND result_artifact_id IS NULL AND result_manifest IS NULL AND rows IS NULL))
);
CREATE FUNCTION guard_request_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' OR NEW.request_id<>OLD.request_id OR NEW.principal_id<>OLD.principal_id
        OR NEW.endpoint<>OLD.endpoint OR NEW.idempotency_key<>OLD.idempotency_key
        OR NEW.body_hash<>OLD.body_hash OR NEW.body<>OLD.body OR NEW.resolved<>OLD.resolved
        OR NEW.scope<>OLD.scope OR NEW.original_response<>OLD.original_response THEN
        RAISE EXCEPTION 'Accepted request identity is immutable' USING ERRCODE='23514';
    END IF;
    IF OLD.status IN ('complete','partial','failed','blocked','cancelled') AND NEW IS DISTINCT FROM OLD THEN
        RAISE EXCEPTION 'Terminal request is immutable' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER request_identity BEFORE UPDATE OR DELETE ON analysis_request FOR EACH ROW EXECUTE FUNCTION guard_request_identity();
CREATE FUNCTION guard_query_result() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP='DELETE' OR NEW.request_id<>OLD.request_id OR NEW.snapshot_id<>OLD.snapshot_id
        OR NEW.template_id<>OLD.template_id OR NEW.template_version<>OLD.template_version
        OR (OLD.status IN ('complete','partial','failed','cancelled') AND NEW IS DISTINCT FROM OLD) THEN
        RAISE EXCEPTION 'Query identity or published result is immutable' USING ERRCODE='23514';
    END IF;
    IF NEW.status IN ('complete','partial') AND NOT EXISTS (SELECT 1 FROM artifact
        WHERE artifact_id=NEW.result_artifact_id AND completion_state='complete') THEN
        RAISE EXCEPTION 'Query result requires a complete artifact' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER query_result BEFORE UPDATE OR DELETE ON query_job FOR EACH ROW EXECUTE FUNCTION guard_query_result();
