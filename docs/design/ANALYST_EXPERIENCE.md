# Analyst experience and interaction design

## Navigation and context

See the [analyst workflow](../runbooks/analyst-workflow.md) for the operating procedure. **Data health** and **Leads** cover release quality and signals. **Providers**, **Provider dossiers** and **Clusters** cover relationships, individual evidence and group evidence. **Cases** holds assigned work, first passes and readiness requests. **Runs** and **Link review** serve operational and identity review tasks. The analytical snapshot selector changes exploration. Open cases retain their pinned evidence.

Use words and icons together for status. Distinguish a completed analysis with no signals, unavailable history, blocked capability, failed execution and partial results. Every count states its unit and denominator. Do not display an aggregate dollar total across HCPCS and NDC.

## Data health

Show source integrity, schema version, observation window, release/extract dates, row coverage, identifier/code quality and capability eligibility. A capability panel lists available/exploratory/blocked states with policy and concrete reasons. Drill-down opens source issues and conservation ledgers. Large source amounts are labeled unreconciled source values; there is no loss counter.

Operator actions such as retry and policy activation are permission-controlled. A missing check appears not evaluated, not green. Empty source selection prompts selecting a registered revision. Contract failure shows the affected adapter/check and a safe operational reason.

## Lead queue

The analyst chooses source issues, analytical anomalies or status reconciliation. The anomaly queue groups windows by lead family and supports rule and provider NPI filters within a snapshot. Each row identifies a provider, role, code, observation window and eligibility.

**Inspect** loads the evidence and related cases for one window. This avoids querying every row on the page and keeps the relationship to the selected signal explicit. Returning to the lead list restores keyboard focus. A change of page, tab, filter or snapshot clears the selection. Case creation pins the selected signal ID. Code and dates identify a new signal case in the worklist, with a short case ID to distinguish repeated titles.

Pagination pins snapshot and filters. Loading preserves filter context. A server failure offers retry; it does not render an empty queue. A genuinely empty completed result states the evaluated population and coverage. A blocked result shows missing prerequisites and any independently available screens.

## Signal and provider detail

Use a two-column detail layout: trigger and observations on the left; scope, quality and review actions on the right. Growth detail shows the nine monthly values, baseline median, threshold, ratios and exact trigger comparisons. Missing months are visible gaps; graphing does not interpolate or zero-fill them. Charts have a table equivalent for keyboard/screen-reader use.

Source extracts display original and normalized fields, physical locators, flags and preview truncation. A “view contributing rows” request launches a bounded query job; full lineage remains separately addressable. Amount displays always show their metric class and qualification.

Provider history is role-aware. Show source observations, reference observation dates, enrollment scope and action timeline separately. Midmonth action dates have a boundary-ambiguity label. Graph views label role co-occurrence, cap the initial neighborhood at 100 nodes and 500 edges, and report hidden edges/truncation. Further expansion uses explicit bounded requests. Provide a table alternative; never infer ownership from proximity in a layout.

## Case workspace

The queue keeps filters and paging in memory across tab changes. **Assigned to me** tracks ownership. **My first passes** lists a reviewer's outstanding case-wide assignments. **Awaiting review** contains submitted readiness requests. Both review queues use the in-review state. Opening a row preserves the case URL across section jumps and **Back to worklist**. Signing out clears local drafts and filters.

The workspace displays the current state, owner, urgency, version and disposition. Role and state determine the next step. Keyboard-accessible buttons move focus to the pinned evidence, requests, provider assessments, first passes, notes, decision, audit history and exports as applicable. Separate 97530 navigation remains inside the investigation.

Case actions follow [the service transition table](API_AND_CASE_SERVICE.md). Enter a fresh rationale for each action. An acknowledged save clears the submitted rationale. A lost response can be retried with the original identifier and payload. A version conflict requires an explicit reload and comparison. Only an eligible editor may reapply the original review note. Reconsider a stale disposition, assignment or approval against current evidence.

Closure requires a deliberate disposition. A duplicate references a different authorized case. The 97530 workflow also requires verified findings for both questions. Provider readiness requires current qualified independent review and a verified person. The server rechecks access, identities and the frozen basis on write. Approval and export do not send a referral.

## Runs and exports

A run view shows durable request ID, resolved revisions/configuration, stage, evaluation outcomes and result snapshot. Progress reflects completed assets/partitions, not a fabricated overall percentage. Retry creates or attaches an execution attempt with the same resolved inputs; changing configuration makes a new request.

The export panel shows the pinned case version, job status and verification result. Downloads require authentication. Failed packaging shows an actionable error. A case edited during packaging displays that the export represents an earlier version and offers a new export command.

## Accessibility and UI verification

Use semantic tables, labeled controls, keyboard navigation, focus restoration after dialogs and non-color status labels. Announce async completion without stealing focus. Format large counts with grouping but provide exact values in details; currency strings retain exact cents. Localize display dates without changing stored UTC timestamps or service-month interpretation.

Verify task flows with synthetic providers: interpret a missing month; distinguish data issue from lead; attach a precise signal window; resolve an edit conflict; invalidate reviewer approval; retrieve an older bundle after a new snapshot. Success means the analyst can explain the trigger and its limits from the screen and export.

## Iteration 13 relationship snapshot boundary

The Providers screen selects qualified NDC exploration snapshots independently from the HCPCS snapshots used by count analysis and case evidence. Both billing and prescribing authorization scopes are required. Explicit requests filter raw NDC, activity months and role-aware subject before bounded SQL selection. Expansion preserves the selected snapshot and limits. The table and graph retain full-cohort known-subset denominators, unknown coverage, hidden counts and distinct observation dates; graph proximity is never evidence of ownership.
