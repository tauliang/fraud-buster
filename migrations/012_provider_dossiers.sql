-- Standalone observations are retained without inventing published signals.
CREATE TABLE provider_dossier (
 dossier_id sha256 PRIMARY KEY, bundle_id sha256 NOT NULL UNIQUE,
 actor text NOT NULL, registered_at timestamptz NOT NULL DEFAULT now(), payload jsonb NOT NULL
);
CREATE TABLE case_provider_pin (
 case_id uuid NOT NULL REFERENCES review_case(case_id), dossier_id sha256 NOT NULL REFERENCES provider_dossier(dossier_id),
 actor text NOT NULL, pinned jsonb NOT NULL, PRIMARY KEY(case_id,dossier_id)
);
CREATE TRIGGER provider_dossier_immutable BEFORE UPDATE OR DELETE ON provider_dossier FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER case_provider_pin_immutable BEFORE UPDATE OR DELETE ON case_provider_pin FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
