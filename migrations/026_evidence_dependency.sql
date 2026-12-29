-- Ordered, append-only observations from a trusted operator or registry receipt.
CREATE TABLE review_edition (
    case_id uuid NOT NULL REFERENCES review_case(case_id),
    source text NOT NULL,
    sequence bigint NOT NULL CHECK(sequence>0),
    observed_at timestamptz NOT NULL,
    actor text NOT NULL,
    digest sha256 NOT NULL,
    dependency jsonb NOT NULL,
    plan jsonb,
    task_id sha256 REFERENCES review_task(task_id),
    PRIMARY KEY (case_id,source,sequence)
);
CREATE TRIGGER review_edition_immutable BEFORE UPDATE OR DELETE ON review_edition
    FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
