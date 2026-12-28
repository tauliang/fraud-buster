-- Each checkpoint keeps its original UTC cutoff, independent of later reminders.
CREATE TABLE review_deadline (
    deadline_id sha256 PRIMARY KEY,
    case_id uuid NOT NULL REFERENCES review_case(case_id),
    policy text NOT NULL,
    first_check timestamptz NOT NULL,
    last_check timestamptz NOT NULL,
    due_at timestamptz,
    missed_at timestamptz,
    task_id sha256 REFERENCES review_task(task_id),
    escalation_id sha256 REFERENCES review_task(task_id),
    generation bigint NOT NULL DEFAULT 0,
    status text NOT NULL
);
CREATE INDEX review_deadline_case ON review_deadline(case_id, policy);
