# Analyst experience and interaction design

## Navigation and context

Primary navigation: Data health, Leads, Providers, Cases, Runs. Maintain a visible analytical snapshot selector with source coverage and release dates. Cases instead show their own pinned evidence snapshots. Switching global context does not alter an open case; the user can explicitly inspect a newer related signal alongside the original.

Use words and icons together for status. Distinguish a completed analysis with no signals, unavailable history, blocked capability, failed execution and partial results. Every count states its unit and denominator. Do not display an aggregate dollar total across HCPCS and NDC.

## Data health

Show source integrity, schema version, observation window, release/extract dates, row coverage, identifier/code quality and capability eligibility. A capability panel lists available/exploratory/blocked states with policy and concrete reasons. Drill-down opens source issues and conservation ledgers. Large source amounts are labeled unreconciled source values; there is no loss counter.

Operator actions such as retry and policy activation are permission-controlled. A missing check appears not evaluated, not green. Empty source selection prompts selecting a registered revision. Contract failure shows the affected adapter/check and a safe operational reason.

## Lead queue

Provide queue tabs for source issues, analytical anomalies and status reconciliation. Filters include snapshot, rule, provider role, code/cohort, observation interval and eligibility. The table displays subject/role, trigger description, observation window, coverage, priority factors, evidence status and related-case count. Queue ordering follows the versioned detection contract.

Group overlapping growth signals under their lead family with an expandable list of windows. The group summary states the number of individual signals and chosen representative; attaching a case requires selecting actual signal IDs. Do not replace old instances with the newest one.

Pagination pins snapshot and filters. Loading preserves filter context. A server failure offers retry; it does not render an empty queue. A genuinely empty completed result states the evaluated population and coverage. A blocked result shows missing prerequisites and any independently available screens.

## Signal and provider detail

Use a two-column detail layout: trigger and observations on the left; scope, quality and review actions on the right. Growth detail shows the nine monthly values, baseline median, threshold, ratios and exact trigger comparisons. Missing months are visible gaps; graphing does not interpolate or zero-fill them. Charts have a table equivalent for keyboard/screen-reader use.

Source extracts display original and normalized fields, physical locators, flags and preview truncation. A “view contributing rows” request launches a bounded query job; full lineage remains separately addressable. Amount displays always show their metric class and qualification.

Provider history is role-aware. Show source observations, reference observation dates, enrollment scope and action timeline separately. Midmonth action dates have a boundary-ambiguity label. Graph views label role co-occurrence, cap the initial neighborhood at 100 nodes and 500 edges, and report hidden edges/truncation. Further expansion uses explicit bounded requests. Provide a table alternative; never infer ownership from proximity in a layout.

## Case workspace

The case header shows state, assignee, version and evidence basis. Tabs contain attached signals, evidence, review notes, decision and audit history. Notes can reference a source row, exhibit or external document. Separate factual observation, interpretation and evidence request fields to help reviewers assess assertions.

Case actions follow [the service transition table](API_AND_CASE_SERVICE.md). Closure requires a disposition and rationale. Readiness shows the frozen basis awaiting a second reviewer. A material edit clearly invalidates an earlier approval. Export readiness does not imply an external referral has been sent.

Optimistic conflict handling: preserve the analyst's unsaved draft, fetch the latest case, display what changed and let the analyst reapply the command deliberately. Never silently overwrite a competing decision or automatically retry a state transition with a new version. Drafts are not evidence until saved; shared deployment drafts should avoid unrestricted browser persistence of sensitive notes.

## Runs and exports

A run view shows durable request ID, resolved revisions/configuration, stage, evaluation outcomes and result snapshot. Progress reflects completed assets/partitions, not a fabricated overall percentage. Retry creates or attaches an execution attempt with the same resolved inputs; changing configuration makes a new request.

Export view lists pinned case version, included bundles, hash verification, completion state and download expiry. Failed packaging shows an actionable error. A case edited during packaging displays that the export represents an earlier version and offers a new export command.

## Accessibility and UI verification

Use semantic tables, labeled controls, keyboard navigation, focus restoration after dialogs and non-color status labels. Announce async completion without stealing focus. Format large counts with grouping but provide exact values in details; currency strings retain exact cents. Localize display dates without changing stored UTC timestamps or service-month interpretation.

Verify task flows with synthetic providers: interpret a missing month; distinguish data issue from lead; attach a precise signal window; resolve an edit conflict; invalidate reviewer approval; retrieve an older bundle after a new snapshot. Success means the analyst can explain the trigger and its limits from the screen and export.

## Iteration 13 relationship snapshot boundary

The Providers screen selects qualified NDC exploration snapshots independently from the HCPCS snapshots used by count analysis and case evidence. Both billing and prescribing authorization scopes are required. Explicit requests filter raw NDC, activity months and role-aware subject before bounded SQL selection. Expansion preserves the selected snapshot and limits. The table and graph retain full-cohort known-subset denominators, unknown coverage, hidden counts and distinct observation dates; graph proximity is never evidence of ownership.
