-- Protected opinions never enter review_case or review_event JSON.
CREATE TABLE independent_round (
 round_id uuid PRIMARY KEY, case_id uuid NOT NULL REFERENCES review_case(case_id),
 policy text NOT NULL CHECK(policy='case_scope_after_both_v1'),
 material_hash sha256 NOT NULL, material jsonb NOT NULL, source_version bigint NOT NULL,
 participants jsonb NOT NULL CHECK(jsonb_array_length(participants)=2 AND participants->0->>'person_id' <> participants->1->>'person_id' AND participants->0->>'sub' <> participants->1->>'sub'),
 started_by text NOT NULL, started_at timestamptz NOT NULL DEFAULT now(),
 disclosed_at timestamptz, retired_at timestamptz,
 UNIQUE(round_id,case_id)
);
CREATE UNIQUE INDEX independent_active_round ON independent_round(case_id) WHERE retired_at IS NULL;
CREATE TABLE independent_submission (
 record_id uuid PRIMARY KEY, round_id uuid NOT NULL REFERENCES independent_round(round_id),
 slot integer NOT NULL CHECK(slot IN (0,1)), opinion jsonb NOT NULL,
 accepted_version bigint NOT NULL, accepted_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(round_id,slot)
);
CREATE TABLE independent_resolution (
 record_id uuid PRIMARY KEY, round_id uuid NOT NULL REFERENCES independent_round(round_id),
 binding jsonb NOT NULL, opinion jsonb NOT NULL, accepted_version bigint NOT NULL,
 accepted_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE independent_command (
 case_id uuid NOT NULL, command_id uuid NOT NULL,
 round_id uuid NOT NULL, namespace text NOT NULL, actor text NOT NULL,
 body_hash sha256 NOT NULL, acknowledgement jsonb NOT NULL,
 event_id uuid NOT NULL REFERENCES review_event(event_id),
 PRIMARY KEY(case_id,command_id), FOREIGN KEY(round_id,case_id) REFERENCES independent_round(round_id,case_id)
);
CREATE TRIGGER independent_submission_immutable BEFORE UPDATE OR DELETE ON independent_submission FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER independent_resolution_immutable BEFORE UPDATE OR DELETE ON independent_resolution FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER independent_command_immutable BEFORE UPDATE OR DELETE ON independent_command FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE FUNCTION guard_independent_round() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Independent rounds are immutable' USING ERRCODE='23514'; END IF;
 IF (NEW.round_id,NEW.case_id,NEW.policy,NEW.material_hash,NEW.material,NEW.source_version,NEW.participants,NEW.started_by,NEW.started_at)
 IS DISTINCT FROM (OLD.round_id,OLD.case_id,OLD.policy,OLD.material_hash,OLD.material,OLD.source_version,OLD.participants,OLD.started_by,OLD.started_at)
 OR (OLD.disclosed_at IS NOT NULL AND NEW.disclosed_at IS DISTINCT FROM OLD.disclosed_at)
 OR (OLD.retired_at IS NOT NULL AND NEW.retired_at IS DISTINCT FROM OLD.retired_at)
 THEN RAISE EXCEPTION 'Independent basis and disclosure are immutable' USING ERRCODE='23514'; END IF;
 IF NEW.disclosed_at IS DISTINCT FROM OLD.disclosed_at AND
 (OLD.retired_at IS NOT NULL OR (SELECT count(*) FROM independent_submission WHERE round_id=NEW.round_id)<>2)
 THEN RAISE EXCEPTION 'Two active first passes required for disclosure' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER independent_round_guard BEFORE UPDATE OR DELETE ON independent_round FOR EACH ROW EXECUTE FUNCTION guard_independent_round();
REVOKE ALL ON independent_round, independent_submission, independent_resolution, independent_command FROM PUBLIC;
-- Readiness requests bind their own trusted submitter independently of account aliases.
CREATE TABLE independent_readiness_binding (
 case_id uuid NOT NULL REFERENCES review_case(case_id), request_version bigint NOT NULL,
 round_id uuid NOT NULL REFERENCES independent_round(round_id), binding jsonb NOT NULL,
 PRIMARY KEY(case_id,request_version)
);
CREATE TRIGGER independent_readiness_immutable BEFORE UPDATE OR DELETE ON independent_readiness_binding FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
REVOKE ALL ON independent_readiness_binding FROM PUBLIC;
