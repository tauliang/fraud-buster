-- Operator-produced evidence. The app never accepts the result of a screen from a client.
CREATE TABLE dive_comparison (
    bundle_id sha256 NOT NULL REFERENCES provider_dossier(bundle_id),
    digest sha256 NOT NULL,
    edition bigint GENERATED ALWAYS AS IDENTITY,
    payload jsonb NOT NULL,
    PRIMARY KEY (bundle_id, digest),
    UNIQUE (bundle_id, edition)
);
CREATE TRIGGER comparison_immutable BEFORE UPDATE OR DELETE ON dive_comparison
    FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
