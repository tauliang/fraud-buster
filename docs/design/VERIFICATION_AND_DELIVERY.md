# Verification and delivery specification

## Acceptance evidence

Implementation acceptance requires computed fixture results, not the presence of tests or these documents. CI uses small synthetic Parquet records with no real provider allegations. Full-source qualification runs separately against pinned manifests and records hardware, engine/lock versions, input hashes and output manifests.

| ID | Requirement | Fixture / action | Required observable result |
|---|---|---|---|
| D01 | Physical identity | Identical payloads in two row groups | Two stable distinct locators across readers/retries |
| D02 | Revision identity | Same label, changed bytes | New revision; old case remains reproducible |
| D03 | Contract safety | Rename required source column | Adapter blocked with diff; no guessed mapping |
| Q01 | Capability separation | Good counts and unresolved huge amount | Count cohort available; monetary comparison blocked |
| Q02 | Conservation | Rows with overlapping invalid flags | Disjoint primary exclusions reconcile; additional flags not summed |
| Q03 | NPI semantics | Blank, all-zero, malformed, bad/valid check digits | Exact categories; no identifier invented |
| Q04 | Source grain | Repeated public spending grain | Diagnostic and aggregation gate; no silent drop |
| T01 | Temporal cardinality | Two overlapping enrollment segments | One source-cell contribution; match/conflict metadata retained |
| T02 | Monthly ambiguity | Midmonth action, later action, missing history | Boundary/later/unknown distinctions; no allocated loss |
| R01 | Exact threshold | Baseline median 25, scores 100/120/150 vs 101/120/150 | First fails; second triggers |
| R02 | Missingness | Omit one baseline month | Not-evaluable; no zero-fill |
| R03 | Half median | Six values whose central mean ends in .5 | Exact median and strict comparison; display rounding irrelevant |
| R04 | Coverage | Missing prescribing role | Excluded from edge, included in coverage; no full-population inference |
| E01 | Reproducibility | Frozen row set and trigger | Independent recomputation matches exact values |
| E02 | Tamper handling | Change evidence payload after hashing | Bundle rejected; no publication/download pretending valid |
| P01 | At-least-once | Repeat dispatch/publication after crash | One effective run/signal identity; no duplicate case |
| P02 | Publication isolation | Crash before commit; concurrent old reader | Prior pointer/reader remain consistent |
| P03 | Activation race | Older publisher with stale generation | Ready old snapshot cannot displace active channel |
| A01 | Idempotent request | Same key/same vs different body | Original response vs 409 conflict |
| A02 | Scope | Unauthorized snapshot/template/export | Denied on server including result retrieval |
| C01 | Concurrent review | Two commands with same expected version | One accepted; second stale conflict, no lost event |
| C02 | Second review | Submitter approves own readiness | Rejected even with both roles |
| C03 | Approval basis | Add material evidence after approval | Approval invalidated; state returns to review |
| C04 | Export pinning | Edit case during package build | Export stays on requested version; newer version disclosed |
| O01 | Restoration | Restore DB and artifact inventory | Original case/event/evidence hashes open correctly |
| O02 | Resources | Exceed query/build bounds | Controlled failure/truncation, no host exhaustion |

## Full-source qualification

Reproduce baseline row counts: HCPCS 238,015,729; NDC 21,515,000; enrollment 65,970,112; revoked 7,547. Verify the [pinned artifact hashes](../evidence/hhs-source-manifest.json). Counts alone are insufficient: record schema, source months, quality conservation, duplicate-grain checks, identifier categories and capability statuses.

Reproduce the initial diagnostics without treating them as fraud labels. New checks, such as check digits or duplicate grains, can change qualification; they must not silently rewrite the historical evidence report. Publish a new dated assessment and policy outcome.

For temporal processing, compare a bounded independently computed set against the bulk result. For every published growth signal, recompute the exact nine-month window and retained contributing rows. Spot-check nontriggered, boundary and excluded windows, not only positive candidates.

## Performance protocol

Record CPU/RAM/storage, thread/memory budgets, dependency lock, source revisions, output size, cache state, runtime, peak RSS, spill and maximum query concurrency. Run cold and warm reads. Separate build completion, publication time and interactive latency. Use representative heavy joins and evidence extraction, not only row counting.

Proposed targets from the architecture: precomputed lead pages/provider summaries p95 <=2 seconds for five concurrent analysts; full baseline pipeline <=four-hour batch budget within configured resource limits. These remain targets until measured. If a target fails, record which stage and adjust design or capacity with evidence.

Use paginated/filter-varied requests and case writes during a build to verify workload isolation. Heavy queries are asynchronous and bounded; they are not included as if equivalent to small lookup latency. Include object/cache transfer cost in shared deployment tests.

## Delivery sequence

| Slice | Deliverable | Exit evidence |
|---|---|---|
| 1 Source foundation | Adapter mappings, revision catalog, physical locators, quality ledgers | D01–D03/Q01–Q04 and full row/hash qualification |
| 2 Count features | Qualified monthly HCPCS facts, feature/lineage manifests | Exact aggregation and duplicate-grain resolution; R01–R03 fixtures |
| 3 Rule and evidence | R001 registry, evaluator, verified bundles, immutable publication | E01–E02/P01–P03 and independent trigger recomputation |
| 4 Analyst case workflow | API, queues, detail views, events, review/export | A01–A02/C01–C04 plus user task walkthrough |
| 5 Temporal/relationship context | Reviewed status mapping, role-aware matches, bounded edges | T01–T02/R04, disclosed program/history limitations |
| 6 Operational pilot | Locked deployment, observability, backups and benchmarks | O01–O02, measured performance and restoration record |
| 7 Optional extensions | Qualified monetary/model/linkage capabilities | Prerequisite evidence and improvement against rule/review baseline |

The first usable path ends at one verified source release → qualified counts → R001 → immutable evidence → reviewed case. Later slices do not delay demonstrating that path. These slices are delivery specifications, not a claim that code or infrastructure has been built.

## Investigation evaluation

Review 20–30 leads plus unflagged controls and borderline examples using independent analyst and program-integrity review. Record sampling method, configuration, coverage, review time, dispositions and disagreement resolution. Report actionable-lead yield and data-defect burden. Do not estimate population fraud prevalence or recall from a selectively reviewed public-data sample without an appropriate reference standard.

Before model promotion, hold the candidate budget and review protocol fixed, compare against deterministic rules, and document subgroup coverage and threshold sensitivity. A model that creates more source-data defects than useful questions should not be promoted.

## Traceability and remaining external decisions

Source methodology governs units, suppression, status interpretation and payment semantics. Record unresolved items as blocked capability inputs: source-authoritative payment meaning, historical program/state context, status-string mapping, dated product references and any restricted claim access. These are explicit external dependencies, not empty engineering sections. The available count workflow can proceed while they remain unresolved.

Every contract change must update the relevant fixture and document version. Release notes identify changes in input revision, policy, candidate population and evidence interpretation. Existing case evidence remains retained and addressable.
