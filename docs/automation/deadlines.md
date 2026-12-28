# Internal deadlines

The worker calls `automation.deadlines.tick` with the [approved roster](routing.md), a scoped administrator and a timezone-aware clock. Without an enabled policy it delivers nothing. Every sweep reads the current case, the latest protected workspace and all disclosed rounds. It reconstructs outstanding work even if the worker missed a previous run.

* An ordinary record request is due through the end of its UTC date. A missing owner or missing date produces an exception for follow-up. Protected requests also honor registry scopes. A request that has been received or resolved stops reminders.
* Sponsor milestones use the approved start date. They run independently of the two investigation questions and disclosure clocks.
* The case review clock starts at first disclosure. Each disclosed line has its own clock. Day 90 and day 180 are exact elapsed UTC cutoffs. The existing follow-up calculations require both independent availability and actual receipt by the cutoff. Subsequent editions can affect the current answer without repairing a missed historical checkpoint.
* The handoff timeout uses the configured interval after assignment and the policy grace period. A timeout records an exception for a scoped supervisor. The next assignment pass excludes the timed-out person.

The task list shows upcoming work immediately. Internal reminder events start within `lead_days` of the deadline, repeat only on status changes, and stop after acknowledgement or completion. Overdue work escalates once per active assignment after `grace_hours`. Completing a source task completes its escalation. Reassignment retains historical events and replaces the former notification. No mail, external contact or automated signature is involved.

Each sweep returns due, overdue, unowned, blocked, upcoming, completed and monitored counts, missed checkpoints, late checks, emitted notices, duplicate notices suppressed, escalations and delivery failures. Investigate any delivery failure or monitoring percentage below 100. Monitoring covers sources visible to the worker. It does not certify that an analyst has read a notification. Use **Cases → Review tasks** to filter and follow links to authorized cases.
