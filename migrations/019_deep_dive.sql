-- The private projection never becomes part of generic case events or exports.
CREATE TABLE dive_revision (
  case_id uuid NOT NULL REFERENCES review_case(case_id),
  version bigint NOT NULL,
  actor text NOT NULL,
  action text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  payload jsonb NOT NULL,
  PRIMARY KEY(case_id,version)
);
CREATE TRIGGER dive_immutable BEFORE UPDATE OR DELETE ON dive_revision
  FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();

CREATE TABLE dive_access (
  sequence bigserial PRIMARY KEY,
  case_id uuid NOT NULL REFERENCES review_case(case_id),
  version bigint NOT NULL,
  actor text NOT NULL,
  operation text NOT NULL,
  occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER dive_access_immutable BEFORE UPDATE OR DELETE ON dive_access
  FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
