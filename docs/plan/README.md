# Fraud Buster implementation iterations

The original roadmap covers **19 iterations**. The first 18 defined 36 deliverables. Iteration 19 added six tasks for local Docker deployment. The ledger records the checks at the time of each iteration. Use [current automated checks](https://github.com/tauliang/fraud-buster/actions/workflows/ci.yml) for the latest build status.

Later work includes the [population screening and cluster investigation](tryharder/README.md) and the [case review workflow](93_REVIEW_WORKFLOW.md). See [measured campaign results](../implementation/1210_ACCEPTANCE.md) and [case review verification](../implementation/EPIC93.md) for completed work and open questions.

Start with the [shared execution contract](EXECUTION_CONTRACT.md) and the [detailed designs](../design/README.md). Plans describe the required checks; implementation reports record which checks actually ran.

The [GitHub epic/story index](GITHUB_ISSUES.md) links each iteration to its native issue hierarchy and dependencies.

## Iteration ledger

| Iteration | Plan | Depends on | Milestone | Status |
|---|---|---|---|---|
| 01 | [Project foundation and contract types](01_FOUNDATION.md) | — | First complete workflow | Verified on `feat/epic01`; commits `74a6914`, `2ad563a`; [acceptance evidence](../implementation/EPIC01.md) |
| 02 | [Operational catalog and artifact storage](02_CATALOG_AND_STORAGE.md) | 1 | First complete workflow | Verified on `feat/epic02`; commits `0674e0d`, `2ac7124`; [acceptance evidence](../implementation/EPIC02.md) |
| 03 | [Verified source registration and downloads](03_SOURCE_INGESTION.md) | 2 | First complete workflow | Verified on `feat/epic03`; story commits `3f7e0cd`, `f2fe3eb`; [acceptance evidence](../implementation/EPIC03.md) includes the review fix and 223 passing tests |
| 04 | [Physical row lineage and typed facts](04_SOURCE_NORMALIZATION.md) | 3 | First complete workflow | Verified on `feat/epic04`; story commits `dc2663b`, `27400d8`; [acceptance evidence](../implementation/EPIC04.md) includes the review fix and 290 passing tests |
| 05 | [Quality ledger and capability eligibility](05_QUALITY_AND_ELIGIBILITY.md) | 4 | First complete workflow | Implemented on `feat/epic05` (stories `2cab4d9`, `f6a27bb`); [acceptance evidence](../implementation/EPIC05.md): 341 tests, 91.36% coverage, final review fixes verified; live qualification requires approved policy/evidence |
| 06 | [Count features and batch asset execution](06_FEATURES_AND_ORCHESTRATION.md) | 5 | First complete workflow | Implemented on `feat/epic06` (stories `f397b4f`, `2a565de`); [acceptance evidence](../implementation/EPIC06.md): 377 tests, 91.36% coverage, review fixes verified; full-source qualification/publication remain later gates |
| 07 | [R001 rule registry and exact evaluation](07_GROWTH_RULE.md) | 6 | First complete workflow | Implemented on `feat/epic07` (stories `8bba0f3`, `cde20ea`); [acceptance evidence](../implementation/EPIC07.md) records 425 passing tests, 91.91% coverage and the scoped evaluation review fix; evidence publication/full-source qualification remain later gates |
| 08 | [Evidence bundles and atomic publication](08_EVIDENCE_AND_PUBLICATION.md) | 7 | First complete workflow | Implemented on `feat/epic08` (stories `abc6782`, `39581f5`); [acceptance evidence](../implementation/EPIC08.md): 473 tests, 91.44% coverage, complete source-to-feature reconciliation review fix; live qualification remains a later gate |
| 09 | [Authorized APIs and durable asynchronous jobs](09_API_AND_DURABLE_JOBS.md) | 8 | First complete workflow | Implemented on `feat/epic09` (stories `6002aa5`, `53b91e4`); [acceptance evidence](../implementation/EPIC09.md): 541 tests, 91.86% coverage, HTTP durability/scope, cancellation and bounded-history review fixes; live OIDC/Dagster deployment and full-source qualification remain later gates |
| 10 | [Case review transactions and frozen exports](10_CASE_SERVICE.md) | 9 | First complete workflow | Implemented; [evidence](../implementation/EPIC10.md); hosted CI blocked by billing |
| 11 | [Analyst workspace and first complete workflow](11_ANALYST_APPLICATION.md) | 10 | First complete workflow | Implemented in [PR #65](https://github.com/tauliang/fraud-buster/pull/65); story commits `fd6e38a`/`c834367`, review fixes `cb482b5`; [verification](../implementation/EPIC11.md). Local coverage/build/API/browser gates passed; hosted CI blocked by account billing. |
| 12 | [Reference observations and R002 status context](12_TEMPORAL_RECONCILIATION.md) | 11 | Context and recovery | Implemented in [PR #66](https://github.com/tauliang/fraud-buster/pull/66) on `feat/epic12`; story commits `6f78b15`/`4401793`, review fixes `c5486ae`; [verification](../implementation/EPIC12.md). Live interpretation remains blocked pending reviewed mapping. |
| 13 | [Qualified product relationships and bounded graphs](13_RELATIONSHIP_EXPLORATION.md) | 12 | Context and recovery | Implemented in [PR #67](https://github.com/tauliang/fraud-buster/pull/67) on `feat/epic13`; story commits `a0c8a5b`/`144c52e`, review fix `16b0bc5`; [verification](../implementation/EPIC13.md). Live product interpretation remains blocked pending reviewed dated mapping; full-source qualification belongs to iteration 15. |
| 14 | [Dependency invalidation, backfills and recovery](14_BACKFILLS_AND_RECOVERY.md) | 13 | Context and recovery | Implemented in [PR #68](https://github.com/tauliang/fraud-buster/pull/68) on `feat/epic14`; story commits `6bbc3fa`/`afdb109`, review fix `e835c13`; [verification](../implementation/EPIC14.md). Full-source and deployment recovery qualification remain iteration 15. |
| 15 | [Deployment, restoration and evaluated pilot](15_PILOT_QUALIFICATION.md) | 14 | Pilot qualification | Tooling implemented in [draft PR #69](https://github.com/tauliang/fraud-buster/pull/69) on `feat/epic15`; story commits `b075ff4`/`684735a`; [verification](../implementation/EPIC15.md). Full-source baseline checks passed; live hosting, full pipeline performance and independent investigator acceptance remain blocked. |
| 16 | [Conditional monetary cohorts](16_MONETARY_QUALIFICATION.md) | 15 | Conditional extension | Implemented in [PR #70](https://github.com/tauliang/fraud-buster/pull/70) on `feat/epic16`; story commits `0e879d1`/`9788d9f`; [verification](../implementation/EPIC16.md). Live payment interpretation, comparable denominators and approval authority remain gated. |
| 17 | [Conditional anomaly model experiments](17_MODEL_EXPERIMENTS.md) | 15 | Conditional extension | Implemented in [PR #71](https://github.com/tauliang/fraud-buster/pull/71) on `feat/epic17`; [verification](../implementation/EPIC17.md). Live experiments and promotion remain blocked pending qualification and independent reviews. |
| 18 | [Conditional enriched entity linkage](18_ENTITY_LINKAGE.md) | 15 | Conditional extension | [Implemented fixture boundary; live enrichment blocked](../implementation/EPIC18.md) |
| 19 | [One-command local Compose](19_LOCAL_COMPOSE.md) | 1–18 | Local evaluation | [Container/browser verification](../implementation/EPIC19.md); [December native Linux and macOS refresh passed](../implementation/1210_OPERATIONS.md) |

Status changes during execution must add commit IDs, the actual verification commands/results and links to a qualification report. “Planned” is not acceptance. Use in progress, verified, blocked or deferred as appropriate; do not mark live capability verified because only its blocked-state test passed.

The [December 10 verification](../implementation/1210_ACCEPTANCE.md) supersedes historical CI availability notes in this ledger. Native Linux backend, UI, build, browser and container jobs executed successfully; billing restrictions mentioned in earlier entries describe their original attempts. Live source, pilot and independent-review requirements retain their separate dispositions.

## Milestones and scope

- **Iteration 08:** verified source-to-count-rule-to-evidence pipeline, accessible through a CLI and immutable catalog.
- **Iteration 11:** first complete analyst workflow: inspect a signal, preserve its evidence, review a case and export a pinned version.
- **Iteration 15:** operational pilot with full-source qualification, measured capacity, restoration rehearsal and independent investigation review.
- **Iterations 16–18:** conditional extensions. Monetary semantics, suitable reviewed model data and enriched linkage attributes have independent prerequisites; these iterations need not run to release the count-based pilot.

Iterations are ordered to minimize shared-interface churn. The default is sequential execution. The three optional extensions depend on the accepted pilot, not on each other; model experiments must not silently depend on unqualified monetary features. If execution is delegated later, isolate changes and preserve these dependencies.

## Proposed code ownership

| Area | Proposed root | Owner of behavior |
|---|---|---|
| Shared contracts/configuration | `src/fraud_buster/contracts/`, `runtime/` | Identity, manifests, exceptions, validated settings |
| Operational database | `migrations/`, `src/fraud_buster/catalog/` | Constraints, repositories, publication |
| Source and batch assets | `ingestion/`, `curation/`, `quality/`, `features/`, `pipelines/` under `src/fraud_buster/` | Integrity, original grains, capability populations, dbt/Dagster |
| Detection/evidence | `src/fraud_buster/detection/`, `evidence/` | Versioned rule evaluation and frozen bundles |
| Serving/review | `src/fraud_buster/api/`, `jobs/`, `queries/`, `cases/` | Authorization, durable requests, review transactions |
| Analyst frontend | `web/` | Snapshot-aware views, conflicts, accessibility |
| Deployment/operations | `deploy/`, `src/fraud_buster/operations/`, `scripts/` | Hosting, measurements, backups and restoration |
| Conditional extensions | `src/fraud_buster/models/`, `linkage/` | Versioned experiments and reviewed identity candidates |

Iteration 01 implements the shared contracts, runtime validation and development environment. The other paths establish future responsibilities. Reuse a shared module once introduced; do not create a second implementation in a later iteration.

## Design acceptance trace

| Design acceptance IDs | Implementing iterations |
|---|---|
| D01 / D02 / D03 | 01, 02, 03, 04, 14 |
| Q01 / Q02 / Q03 / Q04 | 04, 05, 06; conditional monetary/linkage checks in 16, 18 |
| T01 / T02 | 12 |
| R01 / R02 / R03 | 06, 07 |
| R04 | 13 |
| E01 / E02 | 02, 08, 10; extension provenance in 16–18 |
| P01 / P02 / P03 | 06, 08, 09, 14 |
| A01 / A02 | 09, 10, 11, 15 |
| C01 / C02 / C03 / C04 | 10, 11 |
| O01 / O02 | 01, 06, 09, 13, 14, 15 |

See [the acceptance specification](../design/VERIFICATION_AND_DELIVERY.md) for authoritative observable outcomes. Full-source counts and benchmarks are qualification gates in iteration 15; synthetic fixtures in earlier iterations do not replace them.

## Execution boundary

Prepare an implementation worktree/branch using the established repository workflow when execution is requested. Complete each task's test cycle, review its diff and commit focused changes. Never install dependencies or start live ingestion merely to mark these planning documents complete. Scheduling, deployments and external referrals require their own actual execution steps; this roadmap creates none.
