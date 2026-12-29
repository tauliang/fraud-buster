-- Private identity mapping. Only the masked tag is copied into case projections.
CREATE TABLE oig_alias (
 scope_key sha256 NOT NULL, subject_key sha256 NOT NULL, tag text NOT NULL,
 PRIMARY KEY (scope_key,subject_key), UNIQUE (scope_key,tag)
);
CREATE TABLE oig_episode (
 case_id uuid PRIMARY KEY REFERENCES review_case(case_id),
 scope_key sha256 NOT NULL, subject_key sha256 NOT NULL,
 start_date date NOT NULL, end_date date CHECK (end_date >= start_date),
 FOREIGN KEY (scope_key,subject_key) REFERENCES oig_alias(scope_key,subject_key),
 UNIQUE (scope_key,subject_key,start_date)
);
CREATE TABLE oig_pin (
 case_id uuid NOT NULL REFERENCES oig_episode(case_id),
 bundle_id sha256 NOT NULL, version bigint NOT NULL, pin jsonb NOT NULL,
 PRIMARY KEY(case_id,bundle_id),
 FOREIGN KEY(case_id,version) REFERENCES review_event(case_id,sequence),
 UNIQUE(case_id,version)
);
CREATE TABLE oig_exception (
 event_key sha256 PRIMARY KEY, run_id sha256 NOT NULL, reason text NOT NULL,
 scope_key sha256 NOT NULL, episode jsonb NOT NULL,
 actor text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER oig_alias_immutable BEFORE UPDATE OR DELETE ON oig_alias
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER oig_episode_immutable BEFORE UPDATE OR DELETE ON oig_episode
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER oig_pin_immutable BEFORE UPDATE OR DELETE ON oig_pin
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TRIGGER oig_exception_immutable BEFORE UPDATE OR DELETE ON oig_exception
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();

-- Reuse the scope validator installed by migration 014. Include exclusion pins
-- in every existing caller (case history, first-pass queues, tasks and exports).
ALTER FUNCTION case_worklist_scopes(jsonb) RENAME TO case_scopes_v14;
CREATE FUNCTION case_worklist_scopes(document jsonb) RETURNS jsonb
 LANGUAGE plpgsql IMMUTABLE STRICT AS $$
BEGIN
 IF NOT document ? 'oig_refs' THEN RETURN case_scopes_v14(document); END IF;
 IF jsonb_typeof(document->'oig_refs') IS DISTINCT FROM 'array'
    OR jsonb_typeof(COALESCE(document->'provider_refs','[]'::jsonb)) IS DISTINCT FROM 'array'
    THEN RETURN NULL; END IF;
 IF jsonb_array_length(document->'oig_refs') = 0 THEN RETURN NULL; END IF;
 RETURN case_scopes_v14(jsonb_set(document, '{provider_refs}',
     COALESCE(document->'provider_refs','[]'::jsonb) || (document->'oig_refs')));
END $$;
