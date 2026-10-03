-- Additive migration: legacy rows remain readable but lack verified payloads.
ALTER TABLE quality_result ADD COLUMN assessment_id sha256;
ALTER TABLE quality_result ADD COLUMN artifact_id sha256 REFERENCES artifact(artifact_id);
ALTER TABLE quality_result ADD CONSTRAINT quality_payload_pair CHECK
    ((assessment_id IS NULL AND artifact_id IS NULL) OR
     (assessment_id IS NOT NULL AND artifact_id IS NOT NULL AND metrics ? 'ledger_id' AND metrics->>'ledger_id'=assessment_id));

ALTER TABLE capability_result ADD COLUMN decision_id sha256;
ALTER TABLE capability_result ADD COLUMN payload jsonb;
ALTER TABLE capability_result ADD CONSTRAINT capability_payload_pair CHECK
    ((decision_id IS NULL AND payload IS NULL) OR
     (decision_id IS NOT NULL AND payload IS NOT NULL AND jsonb_typeof(payload)='object'
      AND payload ?& ARRAY['decision_id','status','capability','cohort_hash','policy_hash']
      AND payload->>'decision_id'=decision_id AND payload->>'status'=status
      AND payload->>'capability'=capability AND payload->>'cohort_hash'=cohort_hash
      AND payload->>'policy_hash'=policy_hash));

CREATE FUNCTION guard_quality_artifact() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.artifact_id IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM artifact WHERE artifact_id=NEW.artifact_id AND completion_state='complete') THEN
        RAISE EXCEPTION 'Quality assessment requires a complete artifact' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER quality_complete BEFORE INSERT ON quality_result
FOR EACH ROW EXECUTE FUNCTION guard_quality_artifact();
