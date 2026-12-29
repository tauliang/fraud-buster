-- The approved registry holds all claim and service data. Keep immutable
-- references and minimized comparisons separate from general case exports.
CREATE TABLE oig_receipt (
 case_id uuid NOT NULL, version bigint NOT NULL, slot sha256 NOT NULL,
 sequence bigint NOT NULL CHECK (sequence>0), reference sha256 NOT NULL UNIQUE,
 result jsonb NOT NULL, ack jsonb NOT NULL, received_at timestamptz NOT NULL,
 PRIMARY KEY (case_id, sequence), UNIQUE (case_id, version),
 FOREIGN KEY(case_id,version) REFERENCES review_event(case_id,sequence),
 FOREIGN KEY(case_id,slot) REFERENCES oig_draft(case_id,slot)
);
CREATE TRIGGER oig_receipt_immutable BEFORE UPDATE OR DELETE ON oig_receipt
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();

CREATE TABLE oig_rejection (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, case_id uuid NOT NULL REFERENCES review_case(case_id),
 actor text NOT NULL, reason text NOT NULL, created_at timestamptz NOT NULL
);
CREATE TRIGGER oig_rejection_immutable BEFORE UPDATE OR DELETE ON oig_rejection
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
