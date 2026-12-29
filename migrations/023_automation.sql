CREATE TABLE automation_intake (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 event_id sha256 NOT NULL REFERENCES surveillance_run(event_id),
 signal_id sha256 NOT NULL REFERENCES signal(signal_id), case_id uuid REFERENCES review_case(case_id),
 action text NOT NULL, reason text NOT NULL, actor text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(event_id,signal_id,action)
);
CREATE UNIQUE INDEX intake_once ON automation_intake(event_id,signal_id) WHERE action!='split';
CREATE INDEX intake_by_case ON automation_intake(case_id,seq);
CREATE TRIGGER intake_immutable BEFORE UPDATE OR DELETE ON automation_intake
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
CREATE TABLE automation_packet (
 case_id uuid REFERENCES review_case(case_id), version bigint NOT NULL, digest sha256 NOT NULL,
 payload jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(case_id,digest)
);
CREATE TRIGGER packet_immutable BEFORE UPDATE OR DELETE ON automation_packet
 FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
