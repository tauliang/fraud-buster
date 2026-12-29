CREATE TABLE automation_relationship (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 case_id uuid NOT NULL REFERENCES review_case(case_id),
 other_id uuid NOT NULL REFERENCES review_case(case_id),
 decision text NOT NULL CHECK(decision IN ('confirm','dismiss','correct')),
 actor text NOT NULL, reason text NOT NULL, basis jsonb NOT NULL,
 recorded_at timestamptz NOT NULL DEFAULT now(), CHECK(case_id<>other_id)
);
CREATE INDEX relationship_history ON automation_relationship(case_id,other_id,seq DESC);
CREATE TRIGGER relationship_immutable BEFORE UPDATE OR DELETE ON automation_relationship
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
