CREATE TABLE dive_export (
  case_id uuid NOT NULL REFERENCES review_case(case_id),
  version bigint NOT NULL CHECK (version>0),
  created_at timestamptz NOT NULL,
  digest text NOT NULL CHECK (digest ~ '^[0-9a-f]{64}$'),
  record jsonb NOT NULL,
  summary jsonb NOT NULL,
  PRIMARY KEY (case_id,version),
  UNIQUE (case_id,digest)
);
CREATE TRIGGER dive_export_immutable BEFORE UPDATE OR DELETE ON dive_export
    FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
