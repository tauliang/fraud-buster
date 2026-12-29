-- Supplemental identity views never rewrite source facts or pinned cases.
CREATE TABLE link_proposal (
 proposal_id sha256 PRIMARY KEY, proposal_hash sha256 NOT NULL UNIQUE,
 view_key sha256 NOT NULL, payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX link_proposal_view ON link_proposal(view_key);
CREATE TABLE identity_view_version (
 view_key sha256 NOT NULL, version bigint NOT NULL CHECK(version>=0),
 view_hash sha256 NOT NULL UNIQUE, parent_hash sha256 REFERENCES identity_view_version(view_hash),
 payload jsonb NOT NULL, PRIMARY KEY(view_key,version), UNIQUE(view_key,version,view_hash)
);
CREATE TABLE identity_view_head (
 view_key sha256 PRIMARY KEY, version bigint NOT NULL CHECK(version>=0), view_hash sha256 NOT NULL,
 FOREIGN KEY(view_key,version,view_hash) REFERENCES identity_view_version(view_key,version,view_hash)
);
ALTER TABLE link_proposal ADD FOREIGN KEY(view_key) REFERENCES identity_view_head(view_key) DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE link_decision (
 decision_id sha256 PRIMARY KEY, proposal_id sha256 NOT NULL REFERENCES link_proposal(proposal_id),
 view_key sha256 NOT NULL, view_version bigint NOT NULL CHECK(view_version>0),
 actor text NOT NULL, command_id text NOT NULL, body_hash sha256 NOT NULL,
 choice text NOT NULL CHECK(choice IN ('accept','reject')), reason text NOT NULL CHECK(length(trim(reason))>0),
 evidence jsonb NOT NULL, scope jsonb NOT NULL, result jsonb NOT NULL,
 occurred_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(view_key,actor,command_id), UNIQUE(view_key,view_version),
 FOREIGN KEY(view_key,view_version) REFERENCES identity_view_version(view_key,version)
);
CREATE TABLE link_invalidation (
 decision_id sha256 PRIMARY KEY REFERENCES link_decision(decision_id),
 old_view_hash sha256 NOT NULL REFERENCES identity_view_version(view_hash),
 new_view_hash sha256 NOT NULL REFERENCES identity_view_version(view_hash),
 payload jsonb NOT NULL
);
CREATE TRIGGER link_proposal_immutable BEFORE UPDATE OR DELETE ON link_proposal FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER identity_view_immutable BEFORE UPDATE OR DELETE ON identity_view_version FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER link_decision_immutable BEFORE UPDATE OR DELETE ON link_decision FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER link_invalidation_immutable BEFORE UPDATE OR DELETE ON link_invalidation FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
