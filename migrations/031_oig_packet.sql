-- Evidence belongs to the exact scoped origin version. Retries cannot overwrite it.
CREATE TABLE oig_packet (
 case_id uuid NOT NULL,
 pin sha256 NOT NULL,
 body jsonb NOT NULL,
 PRIMARY KEY (case_id,pin),
 FOREIGN KEY (case_id,pin) REFERENCES oig_pin(case_id,bundle_id)
);
CREATE TRIGGER oig_packet_immutable BEFORE UPDATE OR DELETE ON oig_packet
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
