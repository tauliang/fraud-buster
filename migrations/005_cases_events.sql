-- Operational projections change; decisions and accepted export bases do not.
CREATE TABLE review_case (
 case_id uuid PRIMARY KEY,
 principal_id text NOT NULL, idempotency_key text NOT NULL, body_hash sha256 NOT NULL,
 original_response jsonb NOT NULL,
 state text NOT NULL CHECK(state IN ('open','triaged','in_review','ready_for_external_review','closed')),
 disposition text, assignee text NOT NULL, version bigint NOT NULL CHECK(version>=1),
 approval_basis_hash sha256, payload jsonb NOT NULL,
 updated_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(principal_id,idempotency_key)
);
CREATE INDEX case_queue ON review_case(state,assignee,updated_at);
CREATE TABLE case_signal (
 case_id uuid NOT NULL REFERENCES review_case(case_id),
 signal_id sha256 NOT NULL REFERENCES signal(signal_id),
 snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
 bundle_id sha256 NOT NULL REFERENCES evidence_bundle(bundle_id),
 attached_at timestamptz NOT NULL DEFAULT now(), actor text NOT NULL, pinned jsonb NOT NULL,
 PRIMARY KEY(case_id,signal_id)
);
CREATE TABLE review_event (
 event_id uuid PRIMARY KEY, case_id uuid NOT NULL REFERENCES review_case(case_id),
 sequence bigint NOT NULL CHECK(sequence>=1), command_id text NOT NULL, body_hash sha256 NOT NULL,
 actor text NOT NULL, type text NOT NULL, before_version bigint NOT NULL, after_version bigint NOT NULL,
 reason text NOT NULL, evidence_refs jsonb NOT NULL, parameters jsonb NOT NULL, result jsonb NOT NULL,
 occurred_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(case_id,sequence), UNIQUE(case_id,command_id), CHECK(after_version=before_version+1 AND sequence=after_version)
);
CREATE TABLE review_approval (
 approval_id uuid PRIMARY KEY REFERENCES review_event(event_id), case_id uuid NOT NULL REFERENCES review_case(case_id),
 reviewer text NOT NULL, submitter text NOT NULL CHECK(reviewer<>submitter), case_version bigint NOT NULL,
 basis_hash sha256 NOT NULL, valid boolean NOT NULL DEFAULT true
);
CREATE TABLE export_job (
 job_id uuid PRIMARY KEY, case_id uuid NOT NULL REFERENCES review_case(case_id),
 principal_id text NOT NULL, pinned_version bigint NOT NULL, last_event_sequence bigint NOT NULL,
 basis_hash sha256 NOT NULL, basis jsonb NOT NULL,
 state text NOT NULL CHECK(state IN ('queued','running','complete','failed')),
 artifact jsonb, error_code text,
 UNIQUE(case_id,principal_id,pinned_version), CHECK(pinned_version=last_event_sequence),
 CHECK((state='complete' AND artifact IS NOT NULL AND error_code IS NULL) OR (state<>'complete' AND artifact IS NULL))
);
CREATE TABLE export_download (
 download_id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES export_job(job_id), actor text NOT NULL,
 occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER event_immutable BEFORE UPDATE OR DELETE ON review_event FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER case_signal_immutable BEFORE UPDATE OR DELETE ON case_signal FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER download_immutable BEFORE UPDATE OR DELETE ON export_download FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE FUNCTION guard_export_basis() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF (NEW.job_id,NEW.case_id,NEW.principal_id,NEW.pinned_version,NEW.last_event_sequence,NEW.basis_hash,NEW.basis)
 IS DISTINCT FROM (OLD.job_id,OLD.case_id,OLD.principal_id,OLD.pinned_version,OLD.last_event_sequence,OLD.basis_hash,OLD.basis)
 OR OLD.state='complete' THEN
 RAISE EXCEPTION 'Export basis and completed exports are immutable' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER export_basis_immutable BEFORE UPDATE ON export_job FOR EACH ROW EXECUTE FUNCTION guard_export_basis();
