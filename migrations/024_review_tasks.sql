-- Private operational queue. Never merged into the public case payload or an export.
CREATE TABLE review_task (
    task_id sha256 PRIMARY KEY,
    case_id uuid NOT NULL REFERENCES review_case(case_id),
    kind text NOT NULL,
    owner text NOT NULL,
    binding sha256 NOT NULL,
    policy text NOT NULL,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN
        ('pending','paused','accepted','declined','timed_out','acknowledged','completed','superseded')),
    created_at timestamptz NOT NULL,
    due_at timestamptz,
    detail jsonb NOT NULL
);
CREATE INDEX review_task_inbox ON review_task(owner, status, due_at);
CREATE INDEX review_task_case ON review_task(case_id, kind, status);
CREATE TABLE review_task_event (
    sequence bigserial PRIMARY KEY,
    task_id sha256 NOT NULL REFERENCES review_task(task_id),
    actor text NOT NULL,
    action text NOT NULL,
    reason text NOT NULL,
    occurred_at timestamptz NOT NULL
);
CREATE TRIGGER task_event_immutable BEFORE UPDATE OR DELETE ON review_task_event
    FOR EACH ROW EXECUTE FUNCTION reject_provenance_mutation();
