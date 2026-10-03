# Epic 12 verification

`feat/epic12` starts from merged Epic 11 on main at `5b7eb54a2a4a0cac9f367e6eadc41df1c9b8c479`.

## Story 12.1 / #35

`interpret_reference` applies reviewed exact code/description pairs and action strings to original logical rows with canonical physical locators. Enrollment and action date interpretations are separately explicit. A versioned interpretation policy records reviewer/evidence, fixture restriction, history completeness and row budget. The checked-in HHS policy has no reviewed semantic mappings and remains blocked. Synthetic mappings cannot qualify a live cohort.

`match_month` emits one sealed role/NPI/month record regardless of reference multiplicity. Duplicate visible segments retain all distinct physical locators. Half-open intervals preserve inclusive end conversion, open ends only by policy, sentinel/reversed/overflow failures and monthly boundary ambiguity. Contradictory statuses require an actual intersecting interval in the same known reference state/program; missing activity state remains unresolved, and unknown reference state does not create a same-state contradiction. No public match stays unknown; 2026 actions for 2020 activity remain later context. Extract, release and observation dates remain separate, including knowledge observed after the activity month.

Acceptance T01/T02: fictional Medicaid billing subject `1234567893`, February 2020, three same-state enrollment rows produces multiplier 1 with all three locators; February 15 Medicare action produces boundary ambiguity/cross-program context; 2026 action produces no contemporaneous match and one later exhibit. Exact unmapped descriptions are uninterpretable; February 29 converts to March 1; 9999-12-31 conversion overflows visibly; sentinel dates remain unknown. Scope and reference policy hashes are preserved, and malformed metadata, locators, revision/policy reuse and row-budget overflow are rejected.

Focused plus predecessor normalization: 76 passed, reference module branch-aware coverage 97.69% (adapters 97%, temporal 98%). Full Python: 601 passed at 92.22% branch-aware coverage. Initial missing interface and later behavioral RED assertions were observed before GREEN verification.

## Story 12.2 / #36

`evaluate_status` consumes the sealed temporal match and a versioned R002 rule with reviewed category selection. Categories retain configured order. Missing mappings, a mismatched policy hash or unreviewed selection return blocked results with null counts; absent matches remain not evaluable. Later actions alone produce no candidate. R002 contains no loss or improper-payment field.

`build_exhibit` independently rereads complete original publisher Parquet files through pinned adapters, checks hashes, schema, revision identities, row conservation, cohort and bounded population, then seals the policy, rule, original logical records, physical locators, scope and dates. Verification replays interpretation and evaluation. Empty reference revisions are retained in the package identity and authorization scope. `publish_status_context` checks registered source provenance and the pinned activity month before transactional idempotent registration. Missing or corrupt evidence fails visibly.

R002 uses the separate `status_context` table introduced by migration 006. These exhibits are supplemental context, with no R001 case attachment or replacement. The status queue and provider timeline show immutable exhibit IDs, Medicare/Medicaid scope, boundary ambiguity, observation/release/extract dates, original values and locators. Authorization checks the activity and every reference scope. API previews retain at most 100 rows, report truncation, and paginate context identities; full original inputs remain pinned.

Pipeline entry points are `fiscal_sentry.references.exhibits.build_exhibit(snapshot_id, subject, month, sources, policy, rule, artifact_root)` and `fiscal_sentry.references.publication.publish_status_context(connection, snapshot_id, subject, month, sources, policy, rule, artifact_root)`. Each source supplies its registered `revision_id`, immutable `artifact`, pinned `adapter` and `metadata` containing `cohort` and explicit ISO `observed` date, plus optional `release`/`extract`. Trusted pipeline configuration supplies reviewed policies; HTTP exposes only authorized reads at `/v1/snapshots/{id}/status-context` and `/v1/status-context/{id}`. Pilot inputs are complete reference populations of at most 100 MiB, eight sources and the explicit policy row budget. Live qualification and larger-source execution remain gated.

Acceptance T02/E01: fictional Medicaid HCPCS billing month September 2018 and a September 15 Medicare action produce contemporaneous-action/boundary context observed in March 2026. A 2026 effective action remains later context with no candidate. PostgreSQL retries retain one exhibit, changed source bytes create a new identity, earlier exhibits remain pinned, HCPCS-only readers receive restricted context, and corruption returns HTTP 409. Chromium verifies both the status queue and provider timeline against actual API responses.

Initial missing-interface and behavior RED assertions preceded GREEN verification. Focused Epic 12 and detection predecessors: 66 passed at 91.79% branch-aware coverage before additional budget/schema/cohort fixtures. Frontend: 60 passed, every file exceeds its 80% coverage threshold; the new status view has 100% statement/branch/function/line coverage. Production build succeeds. Browser acceptance: six passed. Full-suite results and review follow below.

## Rulings I made

1. Reuse the clean dedicated checkout from updated main after Epic 11 merged. Cost: concurrent branch work needs a separate checkout.
2. Use exact reviewed synthetic mappings for acceptance and keep live HHS interpretation blocked. Cost: live semantic activation needs actual reviewed methodology; no strings are guessed.

3. Store R002 context separately from sealed R001 case bundles. Cost: attaching R002 context to a case requires an explicit later contract extension; timelines identify it as supplemental.

Latest focused verification: 70 tests passed; branch-aware Epic 12 coverage 94.35% (status 90%, exhibits 92%, publication 89%, adapters 97%, temporal 98%). The additional activity-integrity fixture observed HTTP 200 before the fix and HTTP 409 afterward. Full Python before that final read-path fix: 613 passed at 92.20% in 111.32 seconds. Final verification reruns are recorded below.

## Final review and integration

One fresh-context review by `gpt-6-astra` inspected `5b7eb54..4401793`. It reproduced a mixed valid/unmapped reference incorrectly yielding a completed evaluation. The reviewer also noted missing monthly activity counts in the boundary queue; this was promoted from Minor to Important because the design explicitly requires that activity context. Both findings were handled in one TDD fix pass:

- `test_mixed_valid_and_uninterpretable_references_are_not_clean`, with unmapped status, sentinel start and reversed interval: three behavioral RED failures, then GREEN. Valid exhibits remain visible, but unresolved references make evaluation not evaluable with null counts.
- PostgreSQL/API and frontend boundary fixtures: missing activity-field and missing visible count RED failures, then GREEN. Counts come from verified pinned monthly activity and remain explicitly unallocated across reference dates. No payment-loss metric is introduced.

Post-fix focused checks: 73 passed, Epic 12 branch-aware coverage 94.35%, every new Python module above 80%. Frontend: 60 passed; per-file 80% thresholds pass, new status view 100% throughout. Production TypeScript/Vite build passes. No deferred minor findings remain. Final full Python and browser runs are recorded in the exit results below.

Hosted Actions run [37132190862](https://github.com/tauliang/fiscal-sentry/actions/runs/37132190862) completed with no test steps. GitHub's check annotation states that recent account payments failed or the spending limit needs increasing. This is an external hosted-verification blocker; local test evidence is recorded separately.

The reviewer explicitly left three judgments to the implementer. These additional rulings preserve the original order:

4. Live source semantic validity and full-source capacity remain gated; synthetic acceptance establishes neither. Cost: live execution needs reviewed methodology and measured capacity.
5. Hosted CI is externally blocked, so final software verification runs locally and the PR discloses the hosted gate. Cost: hosted verification awaits restored account billing.
6. R002 case attachment remains outside the sealed R001 interface; supplemental timelines preserve the original case bundle. Cost: automatic attachment requires a future explicit contract extension.

## Exit results

Final post-review verification: **617 Python tests passed at 92.21% branch-aware repository coverage** in 112.71 seconds. Epic 12 focused verification: **73 passed at 94.35%**, with every new module above 80%. **60 frontend tests passed**, all per-file 80% gates satisfied; the new status view has 100% coverage. **TypeScript/Vite build passed**. **Six real-API Chromium acceptance tests passed** in 12.2 seconds, including unchanged R001 case review, export, retry, old-evidence and authorization workflows plus R002 queue/provider context.

Both final-review findings are resolved by behavioral RED→GREEN fixtures and this full green suite. No re-review was dispatched. Story 12.1 is `6f78b15`; Story 12.2 is `4401793`; the subsequent review-fix commit records the two verified corrections. No live semantic activation, data ingestion, deployment or merge occurred. Hosted CI remains externally blocked by account billing; live-source mapping validity and full-source capacity remain qualification gates.

Published [PR #66](https://github.com/tauliang/fiscal-sentry/pull/66), `feat/epic12` → `main`. Story commits: `6f78b15` and `4401793`; reviewed correctness fixes: `c5486ae`. The final code-head [hosted run 37132530428](https://github.com/tauliang/fiscal-sentry/actions/runs/37132530428) again had no steps, with the same account billing/spending-limit annotation. The branch remains unmerged.
