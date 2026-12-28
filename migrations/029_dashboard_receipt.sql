-- Aggregate snapshot receipt. Never persist the operational task list or study inputs.
CREATE TABLE automation_dashboard_receipt (
    snapshot sha256 PRIMARY KEY,
    policy text NOT NULL,
    scopes_digest sha256 NOT NULL,
    as_of timestamptz NOT NULL,
    leadership boolean NOT NULL,
    summary jsonb NOT NULL
);
CREATE TRIGGER automation_dashboard_immutable BEFORE UPDATE OR DELETE ON automation_dashboard_receipt
FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
REVOKE ALL ON automation_dashboard_receipt FROM PUBLIC;
