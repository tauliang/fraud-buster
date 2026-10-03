-- Additive publication schema. Feature identities are provisional input hashes;
-- snapshot IDs identify complete analysis/evidence releases in the catalog.
CREATE TABLE evidence_bundle (
    bundle_id sha256 PRIMARY KEY,
    manifest_hash sha256 NOT NULL CHECK (manifest_hash=bundle_id),
    artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id),
    source_snapshot_id sha256 NOT NULL,
    signal_id sha256 NOT NULL,
    payload_hash sha256 NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'
        AND payload ?& ARRAY['bundle_id','signal_id','feature_snapshot_id']
        AND payload->>'bundle_id'=bundle_id AND payload->>'signal_id'=signal_id
        AND payload->>'feature_snapshot_id'=source_snapshot_id)
);
CREATE TABLE artifact_dependency (
    bundle_id sha256 NOT NULL REFERENCES evidence_bundle(bundle_id),
    artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id),
    PRIMARY KEY(bundle_id,artifact_id)
);
CREATE INDEX artifact_dependency_retention ON artifact_dependency(artifact_id,bundle_id);
CREATE TABLE snapshot_manifest (
    snapshot_id sha256 PRIMARY KEY REFERENCES snapshot(snapshot_id),
    artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id),
    payload_hash sha256 NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'
        AND payload ? 'snapshot_id' AND payload->>'snapshot_id'=snapshot_id)
);
CREATE TABLE rule_evaluation (
    snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
    evaluation_id sha256 NOT NULL,
    run_id uuid NOT NULL REFERENCES pipeline_run(run_id),
    rule_hash sha256 NOT NULL,
    config_hash sha256 NOT NULL,
    scope_hash sha256 NOT NULL,
    feature_snapshot_id sha256 NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('completed_with_signals','completed_without_signals','not_evaluable','blocked')),
    enumerated bigint,
    triggered bigint,
    nontriggered bigint,
    not_evaluable bigint,
    artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id),
    payload_hash sha256 NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'
        AND payload ?& ARRAY['evaluation_id','outcome','provenance']
        AND payload->>'evaluation_id'=evaluation_id AND payload->>'outcome'=outcome),
    PRIMARY KEY(snapshot_id,evaluation_id),
    UNIQUE(snapshot_id,run_id,rule_hash,config_hash,scope_hash),
    CHECK ((outcome='blocked' AND enumerated IS NULL AND triggered IS NULL
            AND nontriggered IS NULL AND not_evaluable IS NULL)
        OR (outcome<>'blocked' AND enumerated IS NOT NULL AND triggered IS NOT NULL
            AND nontriggered IS NOT NULL AND not_evaluable IS NOT NULL
            AND enumerated>=0 AND triggered>=0 AND nontriggered>=0 AND not_evaluable>=0
            AND enumerated=triggered+nontriggered+not_evaluable))
);
CREATE INDEX evaluation_rule ON rule_evaluation(snapshot_id,rule_hash,config_hash,outcome);
CREATE TABLE signal (
    signal_id sha256 PRIMARY KEY,
    snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
    evidence_bundle_id sha256 NOT NULL REFERENCES evidence_bundle(bundle_id),
    feature_snapshot_id sha256 NOT NULL,
    family_id sha256 NOT NULL,
    rule_hash sha256 NOT NULL,
    config_hash sha256 NOT NULL,
    subject_npi text NOT NULL CHECK (subject_npi ~ '^[12][0-9]{9}$'),
    role text NOT NULL CHECK (role='billing'),
    program text NOT NULL CHECK (program='Medicaid'),
    publication_state text NOT NULL DEFAULT 'published' CHECK (publication_state='published'),
    payload_hash sha256 NOT NULL,
    payload jsonb NOT NULL CHECK (jsonb_typeof(payload)='object'
        AND payload ?& ARRAY['signal_id','lead_family_id','feature_snapshot_id']
        AND payload->>'signal_id'=signal_id AND payload->>'lead_family_id'=family_id
        AND payload->>'feature_snapshot_id'=feature_snapshot_id)
);
CREATE INDEX signal_subject ON signal(subject_npi,role);
CREATE INDEX signal_rule ON signal(snapshot_id,rule_hash,signal_id);
CREATE INDEX signal_family ON signal(family_id,signal_id);
CREATE TABLE snapshot_signal (
    snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
    signal_id sha256 NOT NULL REFERENCES signal(signal_id),
    priority_rank bigint NOT NULL CHECK (priority_rank>=1),
    PRIMARY KEY(snapshot_id,signal_id),
    UNIQUE(snapshot_id,priority_rank)
);
CREATE INDEX snapshot_signal_queue ON snapshot_signal(snapshot_id,priority_rank,signal_id);

CREATE FUNCTION require_complete_reference() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM artifact WHERE artifact_id=NEW.artifact_id AND completion_state='complete') THEN
        RAISE EXCEPTION 'Published record requires a complete artifact' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER evidence_complete BEFORE INSERT ON evidence_bundle FOR EACH ROW EXECUTE FUNCTION require_complete_reference();
CREATE TRIGGER dependency_complete BEFORE INSERT ON artifact_dependency FOR EACH ROW EXECUTE FUNCTION require_complete_reference();
CREATE TRIGGER evaluation_complete BEFORE INSERT ON rule_evaluation FOR EACH ROW EXECUTE FUNCTION require_complete_reference();
CREATE TRIGGER manifest_complete BEFORE INSERT ON snapshot_manifest FOR EACH ROW EXECUTE FUNCTION require_complete_reference();

CREATE FUNCTION guard_signal_evidence() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM evidence_bundle WHERE bundle_id=NEW.evidence_bundle_id
        AND signal_id=NEW.signal_id AND source_snapshot_id=NEW.feature_snapshot_id) THEN
        RAISE EXCEPTION 'Signal requires matching verified evidence' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER signal_evidence BEFORE INSERT ON signal FOR EACH ROW EXECUTE FUNCTION guard_signal_evidence();
CREATE TRIGGER evidence_immutable BEFORE UPDATE OR DELETE ON evidence_bundle FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER dependency_immutable BEFORE UPDATE OR DELETE ON artifact_dependency FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER evaluation_immutable BEFORE UPDATE OR DELETE ON rule_evaluation FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER signal_immutable BEFORE UPDATE OR DELETE ON signal FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER snapshot_signal_immutable BEFORE UPDATE OR DELETE ON snapshot_signal FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER manifest_immutable BEFORE UPDATE OR DELETE ON snapshot_manifest FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();

CREATE TABLE snapshot_dependency (
    snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
    artifact_id sha256 NOT NULL REFERENCES artifact(artifact_id),
    PRIMARY KEY(snapshot_id,artifact_id)
);
CREATE INDEX snapshot_dependency_retention ON snapshot_dependency(artifact_id,snapshot_id);
CREATE TRIGGER snapshot_dependency_complete BEFORE INSERT ON snapshot_dependency FOR EACH ROW EXECUTE FUNCTION require_complete_reference();
CREATE TRIGGER snapshot_dependency_immutable BEFORE UPDATE OR DELETE ON snapshot_dependency FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
ALTER TABLE signal ADD CONSTRAINT signal_payload_columns CHECK (
    payload->>'rule_hash'=rule_hash AND payload->>'config_hash'=config_hash
    AND payload->'subject'->>'npi'=subject_npi AND payload->'subject'->>'role'=role
    AND payload->'subject'->>'program'=program);
ALTER TABLE rule_evaluation ADD CONSTRAINT evaluation_payload_columns CHECK (
    payload->'provenance'->>'rule_hash'=rule_hash AND payload->'provenance'->>'config_hash'=config_hash
    AND payload->'provenance'->>'feature_snapshot_id'=feature_snapshot_id
    AND ((outcome='blocked' AND payload->'counts'='null'::jsonb)
        OR (outcome<>'blocked' AND (payload->'counts'->>'enumerated')::bigint=enumerated
            AND (payload->'counts'->>'triggered')::bigint=triggered
            AND (payload->'counts'->>'nontriggered')::bigint=nontriggered
            AND (payload->'counts'->>'not_evaluable')::bigint=not_evaluable)));
