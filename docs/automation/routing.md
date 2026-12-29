# Routing and private review tasks

Open **Cases → Review tasks** for private assignments, line opinions, adjudication, readiness requests and handoffs. Select a task type or status, then follow its case link. The worklist retains its separate owned and unassigned queues. Accepting a handoff records receipt. Declining requires a reason, releases the case and excludes that person's accounts from the next automatic selection under the same policy. Acknowledgement never signs a review or approves readiness.

## Enable routing

Set `FRAUD_BUSTER_ROUTING_POLICY_FILE` to an operator-approved JSON file on the application host. Supply the same `routing_policy` object to the worker, alongside the live person authority and matching issuer used by the API. Omit the policy or set `enabled` to false to disable automatic assignment. This example uses fictional people and scopes.

```json
{
  "enabled": true,
  "revision": "2026-12-01",
  "supervisor": "supervisor",
  "handoff_hours": 48,
  "grace_hours": 24,
  "lead_days": 7,
  "roster": [
    {
      "sub": "analyst",
      "roles": ["analyst", "reviewer"],
      "data_scopes": [{"dataset":"hcpcs","program":"Medicaid","provider_role":"billing","cohort":"fictional"}],
      "capacity": 5,
      "programs": ["Medicaid"],
      "available": true,
      "conflicts": []
    },
    {
      "sub": "supervisor",
      "roles": ["administrator"],
      "data_scopes": [{"dataset":"hcpcs","program":"Medicaid","provider_role":"billing","cohort":"fictional"}],
      "available": true,
      "conflicts": []
    }
  ]
}
```

Include every authorized human account, including aliases, and use case IDs for conflicts. List additional distinct reviewers before starting an independent round. Change the revision for each approved change. Review assignment suggestions use current commitments and exclude the owner. Native start commands recheck the selection under a transaction lock. Assignment never substitutes for a valid token, live binding, role, scope or human decision.

Run `automation.routing.route` with a scoped administrator to claim unassigned work, or pass an eligible override account and reason to reassign. Urgent work favors analysts with fewer urgent commitments. Program fit, capacity utilization and account order make ties deterministic. Manual claim and reassignment use the same capacity gate. A supervisor exception requires a named, verified and scoped supervisor. An unavailable supervisor fails closed. Revoke access in the human authority immediately and update the approved roster before the next sweep. Resolve stale reviews by starting a fresh round from the authorized case view. Previously recorded opinions remain sealed through their original disclosure boundary.

The private queue uses `GET /v1/tasks` and `POST /v1/tasks/{task_id}`. Responses require the displayed case version and a permitted action. A reissued response cannot duplicate an audit event. The private task ledger stores evidence references and operational reasons separately from sealed opinions and case exports.
