-- Extend every case discovery authorization predicate to supplemental sources.
-- Fail closed for every origin, including absent or malformed scope metadata.
-- Only the four authorization dimensions participate; revision IDs are lineage.
CREATE OR REPLACE FUNCTION case_worklist_scopes(document jsonb) RETURNS jsonb
 LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE origin text; items jsonb; item jsonb; scopes jsonb; scope jsonb;
 normalized jsonb; result jsonb := '[]'::jsonb; dimension text;
BEGIN
 FOREACH origin IN ARRAY ARRAY['signals','provider_refs','cluster_refs','supplements'] LOOP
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
