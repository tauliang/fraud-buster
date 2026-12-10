-- Investigation evidence has distinct identities from deterministic signal evidence.
CREATE TABLE investigation_run (
 run_id sha256 PRIMARY KEY, config_hash sha256 NOT NULL, payload jsonb NOT NULL
);
CREATE TABLE investigation_snapshot (
 snapshot_id sha256 PRIMARY KEY, run_id sha256 NOT NULL REFERENCES investigation_run(run_id),
 cluster_id sha256 NOT NULL, artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id), payload jsonb NOT NULL
);
CREATE TABLE investigation_dependency (
 snapshot_id sha256 NOT NULL REFERENCES investigation_snapshot(snapshot_id),
 artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id), PRIMARY KEY(snapshot_id,artifact_id)
);
CREATE TABLE investigation_channel (
 channel text PRIMARY KEY CHECK(length(trim(channel)) BETWEEN 1 AND 128),
 generation bigint NOT NULL CHECK(generation>=0), run_id sha256 REFERENCES investigation_run(run_id)
);
CREATE TABLE case_cluster_pin (
 case_id uuid NOT NULL REFERENCES review_case(case_id), snapshot_id sha256 NOT NULL REFERENCES investigation_snapshot(snapshot_id),
 actor text NOT NULL, pinned jsonb NOT NULL, PRIMARY KEY(case_id,snapshot_id)
);
CREATE TRIGGER investigation_run_immutable BEFORE UPDATE OR DELETE ON investigation_run FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER investigation_snapshot_immutable BEFORE UPDATE OR DELETE ON investigation_snapshot FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER investigation_dependency_immutable BEFORE UPDATE OR DELETE ON investigation_dependency FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER case_cluster_pin_immutable BEFORE UPDATE OR DELETE ON case_cluster_pin FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
