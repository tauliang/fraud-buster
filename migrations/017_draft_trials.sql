-- Evaluation only. No join into case notes, export, review decisions or training.
CREATE TABLE draft_trial_event (
    basis sha256 NOT NULL,
    case_id uuid NOT NULL REFERENCES review_case(case_id),
    actor text NOT NULL,
    arm text NOT NULL CHECK (arm IN ('template','assistant')),
    phase text NOT NULL CHECK (phase IN ('start','decision','failure')),
    payload jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (basis,arm,phase)
);
CREATE INDEX draft_trial_protocol ON draft_trial_event ((payload->>'trial_hash'));
CREATE TRIGGER draft_trial_immutable BEFORE UPDATE OR DELETE ON draft_trial_event
FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
REVOKE ALL ON draft_trial_event FROM PUBLIC;
