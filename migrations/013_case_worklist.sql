-- Queue order survives edits, assignment and priority changes.
ALTER TABLE review_case ADD COLUMN queue_ordinal bigint GENERATED ALWAYS AS IDENTITY UNIQUE;
CREATE INDEX review_case_worklist ON review_case(assignee,state,queue_ordinal);
CREATE FUNCTION guard_case_queue_ordinal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.queue_ordinal IS DISTINCT FROM OLD.queue_ordinal THEN
  RAISE EXCEPTION 'Case queue ordinal is immutable' USING ERRCODE='23514';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER case_queue_ordinal_immutable BEFORE UPDATE ON review_case
 FOR EACH ROW EXECUTE FUNCTION guard_case_queue_ordinal();

-- Fail closed for every origin, including absent or malformed scope metadata.
-- Only the four authorization dimensions participate; revision IDs are lineage.
CREATE FUNCTION case_worklist_scopes(document jsonb) RETURNS jsonb
 LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE origin text; items jsonb; item jsonb; scopes jsonb; scope jsonb;
 normalized jsonb; result jsonb := '[]'::jsonb; dimension text;
BEGIN
 FOREACH origin IN ARRAY ARRAY['signals','provider_refs','cluster_refs'] LOOP
  items := document->origin;
  IF items IS NULL AND origin <> 'signals' THEN CONTINUE; END IF;
  IF jsonb_typeof(items) IS DISTINCT FROM 'array' THEN RETURN NULL; END IF;
  FOR item IN SELECT value FROM jsonb_array_elements(items) LOOP
   IF origin='signals' THEN scopes := jsonb_build_array(item->'scope');
   ELSE scopes := item->'required_scopes'; END IF;
   IF jsonb_typeof(scopes) IS DISTINCT FROM 'array' THEN RETURN NULL; END IF;
   IF jsonb_array_length(scopes)=0 THEN RETURN NULL; END IF;
   FOR scope IN SELECT value FROM jsonb_array_elements(scopes) LOOP
    normalized := '{}'::jsonb;
    FOREACH dimension IN ARRAY ARRAY['dataset','program','provider_role','cohort'] LOOP
     IF jsonb_typeof(scope->dimension) IS DISTINCT FROM 'string' OR length(scope->>dimension)=0 THEN RETURN NULL; END IF;
     normalized := normalized || jsonb_build_object(dimension,scope->dimension);
    END LOOP;
    result := result || jsonb_build_array(normalized);
   END LOOP;
  END LOOP;
 END LOOP;
 IF jsonb_array_length(result)=0 THEN RETURN NULL; END IF;
 RETURN result;
END $$;
