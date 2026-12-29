-- Keep routing references out of ordinary case history and exports.
CREATE TABLE oig_draft(
 case_id uuid NOT NULL REFERENCES oig_episode(case_id),
 slot sha256 NOT NULL,
 body jsonb NOT NULL CHECK (body->>'status' = 'draft' AND body->>'sent' = 'false'),
 PRIMARY KEY (case_id,slot)
);
