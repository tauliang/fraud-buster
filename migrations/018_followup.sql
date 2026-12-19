-- Later records have no path back into the original review, scoring or export.
CREATE TABLE followup_evidence (
    sequence bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    round_id uuid NOT NULL,
    case_id uuid NOT NULL,
    finding jsonb NOT NULL,
    evidence_id sha256 NOT NULL UNIQUE,
    received_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor text NOT NULL,
    FOREIGN KEY (round_id,case_id) REFERENCES independent_round(round_id,case_id),
    CHECK ((finding->>'round_id')::uuid = round_id AND (finding->>'case_id')::uuid = case_id)
);
CREATE UNIQUE INDEX followup_version ON followup_evidence
    (round_id,(finding->>'finding_id'),(finding->>'version'));
CREATE TRIGGER followup_append_only BEFORE UPDATE OR DELETE ON followup_evidence
    FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();

CREATE TABLE followup_access (
    audit_id uuid PRIMARY KEY,
    round_id uuid NOT NULL REFERENCES independent_round(round_id),
    action text NOT NULL CHECK (action IN ('view','record','replay','export')),
    actor text NOT NULL,
    accessed_at timestamptz NOT NULL,
    snapshot_hash sha256 NOT NULL
);
CREATE TRIGGER followup_audit_append_only BEFORE UPDATE OR DELETE ON followup_access
    FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
REVOKE ALL ON followup_evidence, followup_access FROM PUBLIC;
