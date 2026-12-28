CREATE TABLE surveillance_run (
 event_id sha256 PRIMARY KEY, channel text NOT NULL, generation bigint NOT NULL,
 snapshot_id sha256 NOT NULL REFERENCES snapshot(snapshot_id),
 mode text NOT NULL, status text NOT NULL, owner text NOT NULL,
 policy text NOT NULL, as_of date NOT NULL, attempts integer NOT NULL,
 reason text, counts jsonb NOT NULL, checkpoint jsonb NOT NULL,
 elapsed_ms bigint NOT NULL, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX surveillance_last ON surveillance_run(channel,mode,updated_at DESC);
