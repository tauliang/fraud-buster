# Epic 93 review workflow implementation plan

> **For agentic workers:** Use superpowers:subagent-driven-development or superpowers:executing-plans task by task. The user approved implementation of issue #93 on `feat/93`; do not pause for another planning approval.

**Goal:** Make the 24 verified standalone HHS anomalies reviewable through the existing case system, with tracked investigation work and independent decisions.

**Architecture:** Extend immutable case projections and authenticated commands rather than creating a second case service. Standalone provider dossiers have their own origin and verified publisher row maps. Structured requests, evidence and assessments feed the existing audit, readiness and export machinery; protected first-pass decisions live outside general case/event projections until disclosure is allowed.

**Tech Stack:** Python 3.12, PostgreSQL, FastAPI, Pydantic, DuckDB/Parquet/PyArrow, existing content-addressed artifacts, React/TypeScript/Zod, Vitest and Playwright. No new application framework.

**Spec:** [Epic #93](https://github.com/tauliang/fraud-buster/issues/93), copied into `docs/design/EPIC93_REVIEW_WORKFLOW.md` for offline implementation.

## Global Constraints

- Start at `main` commit `60b277a6b057afc7e1d3506e06282cbfba958b92`, branch `feat/93`; make one cohesive implementation commit per S1–S6 and push the branch.
- Source datasets, extracted cells, private reports, models, credentials and recordings stay outside Git. The demo uses the actual verified December 11 data, with explicit demonstration decisions and no claim of real independent review.
- Imported leads start unreviewed; never manufacture published signals, graphs, corroboration, fraud probabilities or loss estimates. Missing models and missing evidence remain explicit.
- Preserve source-grain identity, original publisher coordinates, exact R001 arithmetic and all legacy signal/cluster contracts. R002 and credible-cluster activation gates remain unchanged.
- Keep server-side data scopes, expected versions, idempotency, audit immutability and whole-packet export authorization. Different accounts alone do not prove different people.
- Each task writes behavioral tests before production changes and records RED/GREEN results. Final Python and browser suites pass with >=80% statement/branch coverage for new/materially changed review modules; do not lower existing gates.

## Review Focus

- A forged count/row locator or arbitrary submitted filesystem root must not become a verified dossier (S1).
- Two analysts claiming the same unassigned case leave exactly one owner; unauthorized counts and filtering must not leak cases (S2).
- A received file is not a resolved evidence gap or qualified corroboration; unavailable, oversized and corrupt records fail explicitly (S3).
- A dated NY action cannot establish the payer state or an improper payment in a national service-month aggregate (S4).
- Pending independent decisions cannot leak through case reads, event history, retries or historical exports; edits invalidate old review bases (S5/S6).

## Verification environment

Set `FRAUD_BUSTER_TEST_DATABASE_URL` externally to an isolated test database (for example, `postgresql://postgres@localhost/fraud_buster_test`). Run Python from the worktree with `PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=src .venv/bin/python -m pytest`; integration fixtures create and drop unique test schemas. The existing local database is not seeded or replaced. The shared installed venv/node_modules are ignored symlinks. Use the bundled Node 24 runtime for frontend commands. Write detailed logs under this plan's ignored SDD workspace.

### Task 1: S1 — Import and pin standalone provider dossiers

**Files:** Add `evidence/provider.py`, `cases/provider_cases.py`, `api/provider_routes.py` under `src/fraud_buster/`; migration `012_provider_dossiers.sql`; `web/src/features/providers/ProviderDossiers.tsx`; corresponding unit/integration/component tests. Extend case authorization, evidence refs, app registration, case contracts/workspace and export verification as needed for a functioning new origin.

**Interfaces:** `build_provider_dossier(...)`/`verify_provider_dossier(...)` package original-source calculations and row maps; `register_provider_dossier(connection, actor, bundle, settings)` admits only verified artifacts in trusted configured storage; `create_provider_case(connection, actor, key, body)` and an attach command pin `provider_refs` alongside existing `signals`/`cluster_refs`. Register bounded dossier list/detail and create/attach APIs. Case payload `provider_refs` entries expose dossier ID, bundle ID, subject/window/scope and verified bundle; public responses strip filesystem locations.

- [x] RED: isolated/no-model dossier intake, idempotent replay, tampered counts/locators/source hash, wrong scope/root, duplicate and attachment behavior fail for the missing feature.
- [x] Implement native dossier origin, trusted artifact verification and analyst intake/detail UI; keep raw-source verification independent of the report's asserted outcome. Original `physical_ordinal` refers to the publisher file, not the extracted subset.
- [x] GREEN: focused unit/API/case/frontend tests plus affected legacy case/export regressions; record coverage and actual commands.
- [x] Commit S1 with spec, plan and verification evidence: `feat: import verified standalone investigation dossiers (#93 S1)`.

**S1 implementation verification:** Behavioral RED preceded native dossier implementation and source-semantic hardening. The initial full Python run passed 1,136 tests with five explicitly opt-in Docker acceptance skips; final affected case/API/provider/unit regressions passed 683 tests after hardening. Each new/materially changed review module separately exceeds 80% statement and branch coverage (minimums 94.44% statements and 82.14% branches). Frontend coverage passed 96 tests and all existing per-file gates; provider intake achieved 98.43% statements and 97.22% branches. TypeScript/Vite build passed. Detailed commands, JSON coverage, source verification and the coverage exception-arc reproduction are retained in the ignored task report. Worker-thread tracing is tracked alongside multiprocessing; scoped parent/child coverage source filters must match. Existing gates remain unchanged. Final full epic validation and opt-in deployment acceptance remain S6 work.

### Task 2: S2 — Discover, claim and prioritize review work

**Files:** Add `cases/worklist.py`, `api/worklist_routes.py`, migration `013_case_worklist.sql`, `web/src/features/cases/CaseWorklist.tsx`, and corresponding tests; extend commands/transitions/App/lead queue.

**Interfaces:** `list_cases(connection, actor, filters, cursor, limit)` returns bounded authorized summaries and stable cursor; `related_cases(...)` returns scoped links. Audited `claim`, `unassign`/authorized `assign`, and `set_priority` commands reuse event/version handling. Unassigned is explicit empty assignee, with administrator-controlled reassignment and atomic analyst claiming.

- [x] RED: list/filter/cursor scope leakage, same-version concurrent claims, unauthorized reassignment and priority rationale tests.
- [x] Implement my/unassigned/awaiting-review views, direct case URLs, related-case links and priority UI without changing analytical ranking.
- [x] GREEN: API/transaction/component tests, legacy assignment regressions and >=80% changed-module coverage.
- [x] Commit: `feat: discover claim and prioritize review cases (#93 S2)`.

**S2 implementation verification:** RED captured missing worklist discovery and the stale provider-attachment reapply regression before implementation. Final affected Python case/API/provider/unit coverage passed 714 tests; all seven measured new/material modules separately exceed 80% statement and branch coverage (minimums 94.74% statements and 84.38% branches; new worklist/routes are 100% for both). Frontend coverage passed 107 tests and every existing per-file gate; worklist reached 100% statements/95.45% branches and provider dossiers 98.07%/93.69%. Final TypeScript/Vite build and diff checks passed. A final focused PostgreSQL regression plus three worklist UI tests verify the explicitly labelled individual-lead provider/code/window semantics: cluster-only cases remain discoverable through general queues without invented subject tuples. Discovery authorizes every origin scope inside a materialized SQL predicate before filtering/counts/pagination, with immutable queue ordinals and actor/scope/filter-bound cursors. Atomic claims, scoped administrative reassignment, priority rationale, legacy creation hashes, actual related links/authenticated deep links and explicit stale-attachment reload/reapply have behavioral regressions. Review fixes add same-hash case-link reopening with native modified-link behavior and clear prior attachment versions before every latest-case reload. Detailed commands and JSON coverage remain in the ignored task report. Final full epic/deployment validation remains S6 work.

### Task 3: S3 — Track requests and pin supplemental evidence

**Files:** Add `cases/records.py`, migration `014_evidence_scopes.sql`, `api/record_routes.py`, `web/src/features/cases/EvidenceRequests.tsx`, and tests; extend case command models/workspace/contracts and retention.

**Interfaces:** `create_evidence_request`/`update_evidence_request` and `attach_supplement` command handlers update `evidence_requests`/`supplements` projections under existing event locks. Evidence requests have question/records/owner/due date/status/reason/response IDs. Supplements use bounded bytes or catalog IDs, never caller-selected readable roots, and retain provenance/applicability. Download is authorized and verifies the digest. Migration 014 must extend the centralized `case_worklist_scopes(document jsonb)` function to require every `supplements[].required_scopes` entry before worklist/related filtering, counts and pagination; leave applied migration 013 unchanged.

- [x] RED: draft/requested/received/unavailable/resolved transitions; received != resolved; wrong-scope/corrupt/oversized attachments; missing-response resolution and draft request no-send tests.
- [x] Implement request/response UI and supplemental source metadata; all new references remain provisional. An unavailable request needs a reason and remains an evidence gap.
- [x] GREEN: API/case/component/security and retention checks with >=80% coverage.
- [x] Commit: `feat: track investigation records and supplemental exhibits (#93 S3)`.

**S3 implementation verification:** Behavioral RED captured missing draft request workflow, typed/unknown source metadata, authenticated download transport, second-supplement readiness invalidation, malformed-origin authorization and export scope admission before retry/version checks. Final fresh affected Python case/API/provider/unit/retention verification passed 792 tests; every one of twelve selected modules exceeds 80% statements and branches (minimums 94.74% statements and 85% branches; new records and record routes are 100% for both). Full frontend coverage passed 120 tests with all existing per-file gates, including EvidenceRequests 99.18% statements/98% branches and CaseWorkspace 94.48%/95.4%. TypeScript/Vite build and diff checks passed. Requests distinguish preparation, receipt, unresolved unavailability and explicit response-backed resolution; attachments stay provisional, validate bounded bytes/typed provenance under trusted storage, extend centralized authorization before counts or export admission, and use authenticated digest-verified inert downloads. Audit deltas omit uploaded bytes, existing recursive retention protects CAS references, material changes invalidate readiness, scheduling preserves it, and historical exports retain their frozen inputs. Applied migration 013 and legacy unused-feature hashes remain unchanged. Detailed RED/GREEN commands, coverage and limitations are recorded in the ignored S3 report. Full epic/deployment/browser acceptance and readable expanded exports remain S6 work.

### Task 4: S4 — Assess explanations and reconcile applicability

**Files:** Add `cases/assessments.py`, `web/src/features/cases/InvestigationAssessment.tsx`, and tests; extend command schemas, scope and material-basis hashing.

**Interfaces:** `record_provider_assessment` records mechanism, facts, interpretation, explanation checks with result/rationale/evidence IDs, temporal applicability/reconciliation, unresolved questions and requested records. Map explained/data_defect/unresolved/supported_concern to explicit assessment states without changing criminal or monetary conclusions.

- [x] RED: Infinity unknown-payer/adjudication remains unresolved; T1021 count/intensity units; cited contractor explanation; unlinked evidence; invalid dates; changed evidence invalidating readiness.
- [x] Implement structured UI and server validation using existing temporal/reference contracts; unknown stays unknown and attachments do not become independent facts.
- [x] GREEN: assessment unit/API/UI and existing readiness regressions with >=80% coverage.
- [x] Commit: `feat: record lead assessments and applicability checks (#93 S4)`.

**S4 implementation verification:** Behavioral RED preceded the missing assessment command/UI, explicit data-defect discovery, dimensionless-ratio units and stale dossier-citation fixes. The final affected unit/native case/API/provider/retention suite passed 821 tests, with each of thirteen selected modules separately above 80% statements and branches; the new assessment module achieved 100% for both. Full frontend coverage passed 124 tests and every unchanged per-file gate; the assessment UI reached 100% statements/85.71% branches. TypeScript/Vite build passed. Eight existing real API/PostgreSQL Playwright review tests passed using the installed Chromium; the observed disposition-selector ambiguity is fixed with an exact, workspace-scoped accessible role, while an optional executable override preserves CI defaults. Native source counts remain released lines without a beneficiary denominator, payer state or adjudication; numeric supplement context distinguishes source-cell lines per beneficiary from dimensionless growth ratios. Provisional reconciliation reuses month_interval, retains source and supplement windows/dates separately, records unknowns/conflicts and preserves requested versus server-recorded outcomes. Assessments do not close cases or establish fraud/loss; explicit data_defect disposition remains separate and discoverable. Material assessment changes invalidate readiness; unused-feature hashes and original dossiers stay unchanged. Detailed RED/GREEN commands, module percentages, self-review and limitations remain in the ignored S4 report. Full epic/deployment/complete new-origin browser acceptance remains S6 work.

**S4 review correction:** A baseline-only supplemental observation now compares against the complete pinned nine-month dossier window. Native source and scoring calculations stay unchanged. Structured reconciliation and the UI identify the complete dossier bounds separately from `scoring_month_action_comparisons`, so baseline context is not mislabeled outside the dossier. Unit/API/export regressions reproduce the original defect and verify corrected frozen context. Covering assessment/native case/provider regressions pass 191 tests with assessment coverage at 100% statements/100% branches; full frontend coverage now passes 125 tests, with the assessment UI at 100% statements/89.61% branches, and TypeScript/Vite build passes. Detailed fix commands/results remain in the S4 report.

### Task 5: S5 — Independent first-pass review and resolution

**Files:** Add `cases/independent.py`, migration `015_independent_reviews.sql`, `api/independent_routes.py`, `web/src/features/cases/IndependentReview.tsx`, and tests. Extend protected case/event/export projections and trusted identity service configuration.

**Interfaces:** `start_independent_review`, `submit_independent_review`, `resolve_disagreement`, and `independent_review_view` bind a frozen material basis to protected first-pass records. Verified person identity is supplied by a trusted server-side operator/IdP mapping, not request fields; missing mapping blocks qualification. Decision content is separate from ordinary event parameters/results until both reviewers submit.

- [x] RED: same-person aliases, self-approval, missing person authority, stale basis, hidden decisions in read/event/retry/export paths, disagreement and adjudicator independence, reassessment after material edits.
- [x] Implement authenticated protocol and reviewer UI preserving both opinions and unresolved disagreement; no generated real reviewer identities or decisions.
- [x] GREEN: unit/API/transaction/component tests plus readiness/export regressions and >=80% coverage.
- [x] Commit: `feat: protect independent review and resolve disagreements (#93 S5)`.

**S5 implementation verification:** S5 is complete, independently reviewed and pushed at `0cb0ed42f613aaca2af9348cb019e8ef3d319b67`. Behavioral privacy/identity/material tests and review corrections cover same-person aliases, missing/expired authority, protected first passes and retries/exports, scope-safe concurrent reads, disagreement/adjudication and stale UI qualification after case edits/reloads. Final covering Python verification passed 269 tests; the independent-review module measured 96.75% statements and 90% branches. Full frontend coverage passed 135 tests and all existing per-file gates; TypeScript/Vite build passed. Current qualification remains separate from historical recorded state. These are synthetic software checks and do not claim genuine human review. Full final epic verification remains S6 work.

### Task 6: S6 — Frozen exports, real-data intake and recorded walkthrough

**Files:** Extend cases exports/export_worker/retention; add a trusted local screening intake CLI/script and explicit loopback real-data demo launcher; update README/runbook; add browser end-to-end and export/migration/authorization tests and verification record `docs/implementation/EPIC93.md`.

**Interfaces:** Existing export jobs add readable summary and machine-readable manifest for provider dossiers, requests, supplements, assessments and permissible review results. A local importer converts all 24 existing selections using original publisher data and records accepted/duplicate/failed per record. A demo launcher uses an isolated database/schema and externally configured storage, with actual data but clearly identified demonstration workflow decisions.

- [x] RED: immutable old exports after edits/rescores; missing/corrupt new-origin artifacts; whole-packet authorization; protected pending review; bounded 24-record intake and failure accounting; complete browser flow.
- [x] Implement readable summary and complete manifest, trusted intake and guarded actual-data launcher; document identity setup, configuration, no-send behavior and reproduction.
- [x] Complete actual source-verified native intake of all 24 leads and verify the compiled UI/worklist and complete demonstration rehearsal.
- [x] Complete exact post-investigation intake replay and the 600-second actual browser video of Infinity/T1021 evidence and investigation workflow; keep receipts/media outside Git with reproduction scripts and narration/transcript.
- [x] GREEN: per-file browser coverage, TypeScript/build, final Playwright and dependency/migration checks; retain focused correction coverage.
- [x] Complete independent integration review and the scoped history-race correction/review with no additional findings or deferred minors.
- [x] Complete the fresh full Python run and independent changed-module statement/branch audit on the final frozen source; retain the unchanged >=80% gates.

**Closing procedure:** Use the single S6 commit `feat: export and demonstrate auditable anomaly investigations (#93 S6)`, formally review the committed whole-branch package before push, then publish the six implementation commits and a draft PR from `feat/93` to `main`. The PR records the final committed source identity, exact checks and private media/receipt outcomes.

**S6 implementation and aggregate verification:** Focused exports/retention passed 136 Python tests and demo factory/routes ten. The final trusted-scope correction passed 79 focused tests, with intake 96.77% statements/87.20% branches. The final full Python run after the scope/history corrections passed 1,434 tests with five exact Docker opt-in skips and 136 existing warnings in 587.80 s, exit 0: statements 11,041/11,459 (96.3522%), branches 3,366/3,980 (84.5729%) and combined coverage 93.3156%. All 23 measured changed modules separately pass >=80% statements and branches (minimum branch coverage: exports 84.375%). The 288-file source/config/test manifest had zero drift. Frontend coverage remains 145 tests in 19 files at 97.97% statements/94.61% branches with all unchanged per-file gates and TypeScript/Vite build passed. Final real API/PostgreSQL Playwright passed all ten tests in 21.5 s after the history correction. All 142 installed Python dependencies are compatible; the isolated owned runtime passed its 16-migration bootstrap.

**S6 integration correction:** Independent review found one event-history authorization/rowset race. History reads now retain the shared case row lock from current whole-case authorization through bounded page selection and materialization. Four real service/HTTP tests across full and paginated history were RED before the correction and GREEN after; 285 covering tests passed, with service coverage at 95.19% statements/86.36% branches. The tradeoff is brief writer waiting during a history read. Scoped re-review passed with no additional findings or deferred minors. This correction remains within the single S6 integration commit.

**S6 actual-data verification:** The importer independently verified original publisher source and admitted 24 records: 24 accepted, zero duplicate and zero failed, initially open/unassigned/unreviewed with 24 initial events and zero independent rounds. The compiled UI reached readiness and listed all 24 cases. The final post-investigation replay returned zero accepted/24 duplicate/zero failed; hashes of all 24 cases and 42 events were unchanged, and all five independent-review tables remained empty. A separate replay receipt preserved the successful health receipt. The final video is complete: 600.000 seconds, ten chapters, 1600×1000 H.264/AAC 48 kHz mono, approximately 27.8 MB, with private transcript, offline voice and reproduction/assembly scripts. First/middle/final frames were checked without authentication secrets, and audio measured −18.2 dB mean/−2.4 dB maximum. Native JSON/HTML hashes verified; later-note re-downloads were byte-identical, including all nine original Infinity rows. Both leads remain unresolved; no genuine human review or outreach occurred. External execution provenance accurately records base `0cb0ed4`, dirty state and the executing importer digest beginning `86870afb`, with full source manifests retained for verification. [Epic 93 implementation and verification](../implementation/EPIC93.md) records the final proof, source identity and exact skip list; [intake](../runbooks/SCREENING_INTAKE.md), [demo](../runbooks/REAL_DATA_DEMO.md) and [person-authority](../design/INDEPENDENT_REVIEW_AUTHORITY.md) guides provide operator configuration. Private paths, inputs, receipts and media remain outside Git. The closing publication record belongs in the PR; no fraud/loss or current-billing conclusion is claimed.
