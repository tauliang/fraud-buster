# Supervisor and leadership reporting

An administrator opens the supervisor view or requests `GET /v1/automation/metrics`. Refresh to take a new UTC snapshot. The server checks all case, exhibit and protected-edition scopes before counting. Drill-down opens the ordinary case service, which repeats authorization. The 100 most urgent open cases appear first. Reviewers still need a review role to open them. An immutable receipt stores the snapshot digest, policy, scope digest and aggregates without task links, study inputs, team names or notes.

For a briefing use **Mask for leadership**. This calls `?leadership=true` on the server. The projection drops case links, teams, outcome detail, exact run times and the protected study. It suppresses cells below the configured threshold, including complementary sample groups. It offers no arbitrary filtering or export. Do not distribute the operational response. A masked or missing measure displays as unknown.

## Metric dictionary

| Measure | Observation and denominator |
|---|---|
| Workload | Open cases by team. Stage age starts at the last state transition. Inflow and completed cases use a rolling 30-day UTC window. Completed means currently closed. |
| Control failures | Unowned, blocked and overdue open cases. Evidence gaps come from the latest checklist. Rework counts returns and reopens. Unsupported citations, overrides and draft corrections come from their corresponding checks. A split is a potential false merge. An unavailable adjudication record leaves overturned decisions unknown. |
| Health | Last successful live run and hours since success. Blocked, retrying and exhausted runs count as failures. Retries count additional attempts. A partial run is separate from a completed run with zero signals. |
| Ingestion and validation, 100% | Live releases with an automatic check and a recorded pass or block over recorded releases. |
| Screening, 100% | Triggering and nontriggering evaluations over enumerated windows after excluding ineligible units. |
| Consolidation, 95% | Created, linked and replayed signals over recorded intake decisions. Held work remains outstanding. |
| Preliminary investigation, 90% | Automatically prepared exhibits over applicable evidence items. |
| Hypotheses, 80% | Executed checks over applicable checks. Missing evidence does not count as executed. |
| Requests, 95% | Usable unsent drafts over required requests. |
| Monitoring, 100% | Due checkpoints checked by the cutoff and observed through it without a missed deadline, over all recorded due checkpoints. |
| Briefs, 90% | Verified automatically prepared briefs over eligible packets, independent of attestation. |
| Quality, 95% | Executed checks over applicable checks, including checks that identify a failure. |
| Routine effort, 70–85% reduction | [Matched investigator pilot](150-evaluation.md) with uncertainty, controls and quality results. Historical or synthetic exercises cannot establish savings. |
| Finance | Final source amounts, possible discrepancies, independently confirmed improper payments and actual recoveries are distinct measures in cents. Do not sum them. A correction supersedes a prior record. A reversal replaces it with zero. Unverified records contribute nothing. |

Operational coverage is descriptive of observed work. Neither a high completion rate nor a lower measured effort establishes investigative quality. Inspect missed concerns and subgroup harm before considering a change. Without a preregistered investigator cohort and independently verified follow-up, effort stays unmeasured.

## Protected configuration

The optional reporting file is disabled by default. In the OIDC service set `FRAUD_BUSTER_METRICS_FILE` to the absolute path of an operator-managed JSON file of up to 16 MiB. Restart the service after any change. Keep this file private and mount it read-only. Unknown and duplicate keys fail validation. `metrics_min_cell` defaults to 5 with a minimum of 2. `metrics_stale_hours` defaults to 24. `metrics_teams` maps authenticated subjects to approved team labels. Leave the optional `evaluation_study` unset until a custodian provides the frozen protocol, independently verified outcomes and matched assisted measurements. The dashboard accepts no user-supplied labels.

Optional `finance_records` contains custodian-verified settlement entries. Each requires a unique `record_id`, authority scopes, UTC `verified_at`, final and verified flags, a source evidence digest, nonnegative integer cents and a category of source, possible, improper or recovered. Use `supersedes` for a replacement. Repeated deliveries must be identical. Never populate this ledger from published line counts, provisional traces or extrapolated savings. Keep these inputs outside the repository.
