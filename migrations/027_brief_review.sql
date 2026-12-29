-- Internal, append-only review. This table cannot change the investigation or trigger a delivery.
CREATE TABLE automation_brief_review (
    case_id uuid NOT NULL REFERENCES review_case(case_id),
    digest sha256 NOT NULL,
    actor text NOT NULL,
    payload jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (case_id, digest, actor)
);
CREATE TRIGGER automation_brief_immutable BEFORE UPDATE OR DELETE ON automation_brief_review
FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
REVOKE ALL ON automation_brief_review FROM PUBLIC;
