# December 10 backlog acceptance

This branch starts from main `d087042` and integrates the twelve investigation stories previously retained on `feat/tryharder`. It also fixes execution, model checkpoint, benchmark, graph and evidence-verification defects identified during independent review. The initial issue inventory contained 23 open issues.

Software acceptance is separate from a reviewed fraud finding, live monetary qualification, probabilistic identity activation and model promotion. Conditional software uses the explicit deferred-activation rule in [the execution contract](../plan/EXECUTION_CONTRACT.md#conditional-work). Missing source authority or independent reviews remain missing.

## Verification record

The optimized implementation at `0f8ebb9` passed the full local Python suite: **1,116 passed, five opt-in Docker tests skipped**, **136 warnings**, **471.83 seconds** and **89.86% combined coverage**. No tests were deselected. The run used the isolated checkout with the same locked Python/model environment; production source and tests stayed unchanged throughout the run. Its four test-only marker names use the final `FRAUD_SCOUT_` prefix. The separate actual container checks below cover the five opt-in skips. The preceding implementation at `69b60ab` also passed all 1,105 then-existing tests with 89.80% coverage.

Every investigation module and the new shared dispatcher separately exceeds **80% statements and 80% branches**, verified from the complete local coverage JSON. Representative statement/branch results: campaign **93.42% / 83.82%**, checkpoints **97.44% / 85.00%**, execution **87.32% / 81.67%**, entity groups **96.53% / 86.67%**, evaluation **99.15% / 94.12%**, model runner **93.69% / 85.19%**, cohort I/O **100% / 100%**, communities **96.67% / 83.33%**, similarity **98.59% / 96.43%**, and shared analysis **93.36% / 84.09%**. No exclusions or gate reductions were added. Multiprocessing coverage measures supervised worker paths.

Local UI verification passed **91 tests across 14 files**, with **96.38% statement coverage** and **93.60% branch coverage**. The production TypeScript/Vite build passed. The optimized implementation passed **nine actual API/PostgreSQL browser workflows in 16.0 seconds**; the preceding combined implementation also passed in 15.7 seconds. The build's large-bundle warning remains an optimization consideration.

The exact `948d9d3` [Linux CI run](https://github.com/tauliang/fraud-scout/actions/runs/48583593224) passed both jobs: 1,048 Python tests, 91 UI tests, production build, nine API/PostgreSQL browser workflows, five actual container lifecycle checks and two compiled-browser journeys. The ordinary Python job's five Docker skips are covered by the separate actual container job. The same five lifecycle checks and two browser journeys passed locally on macOS arm64. See [operational evidence](1210_OPERATIONS.md) for versions, timings, artifacts, cleanup and the distinction between fictional workflow tests and a real-source pilot.

The later `d7904af` [push run](https://github.com/tauliang/fraud-scout/actions/runs/48601070175) passed with **1,104 Python tests, six skips, 89.32% coverage and 622.45 seconds**; the sixth skip is a Darwin-only native-observation test that passed locally on macOS. UI/build and nine API/browser workflows passed; the separate Linux job passed all five container tests and two browser journeys. A PR rerun reached the original 15-minute job limit while tests were still advancing. Commit `22e5ccd` increased only the CI test-job allowance to 25 minutes; its [push](https://github.com/tauliang/fraud-scout/actions/runs/48616673784) and [PR](https://github.com/tauliang/fraud-scout/actions/runs/48616683853) runs both passed. Analytical limits and test/coverage assertions were unchanged. Per-module percentages above are local macOS measurements; inactive Darwin code gives lower execution-module coverage on Linux, so they are not represented as per-module Linux results.

## Measured cohort I/O fix

The real frozen run's similarity pass spent substantial time preparing repeated queries across all 256 feature files. A two-second native sample recorded 127/155 main-thread samples under DuckDB execution, including 76 in preparation and 24 in recursive join/statistics planning. The sampled worker used about 515 MB RSS. This identifies a query-planning hotspot; it is not evidence of memory exhaustion or a complete stage-time attribution.

The implementation now inventories each file's family column once, retains **every** matching partition, and uses those sources in similarity and community queries. It preserves the full union's column order/type promotion, all family/month filters and graph budgets, including isolated seeds. Similarity loads trusted preprocessing once per current family. Source qualification, fitted models, seed selection and clustering rules are unchanged.

On a small **synthetic** 256-file workload, 32 monthly similarity queries took 2.080 seconds with all-file planning and 0.106 seconds with complete indexed sources, plus 0.114 seconds for inventory. Model loading/transform work fell from 0.442 to 0.025 seconds. Twelve graph projections took 2.499 versus 0.064 seconds, plus 0.092 seconds for inventory across both matching files. Rows, matrices, memberships, graph IDs, weights, boundaries and stability matched exactly. These warm synthetic measurements are regression evidence, not a national runtime guarantee. All 93 affected tests and the subsequent full suite passed; independent review found no unresolved defects.

## Real-source execution

The December campaign freezes source commit `948d9d3478538408e70df3b14dbd6a89898184b0` and protocol `d2d9a52d7a33be1006759ce4f3c01346499b64d385fcd4a3120d5c01e48f8b6f`. Its checkout remains unchanged during execution. Later changes are separately tested; they do not retroactively change this campaign's provenance.

Population qualification is a verified adoption of the original complete run, not a new cold benchmark. Software verification also ran on the host during the campaign; the timings below are operational observations rather than an isolated performance benchmark. It accounts for **238,015,729** HCPCS source cells: **229,765,307 selected**, **7,875,538 unusable billing identities** and **374,884 unsupported codes**. All 256 partitions are complete. Qualification manifest: `1edcb505d4df91198f21ccce4d970fdc0a964e64c9d732bdb5b70a703be00bea`.

Features were rebuilt under the frozen December method. All **256 / 256** buckets completed, yielding **129,684,323** provider/code/month observations: **64,789,565 history-evaluable** and **64,894,758 with insufficient history**. Feature computation took **725.94 seconds**, with **6,608,175,104 bytes** peak stage RSS. The outer supervised process-tree measurement was **737.61 seconds / 6,840,860,672 bytes**; these are distinct measurement boundaries. Feature manifest: `1400ebcb1ed288246cb9e6f89a3dcecef54ae8f41d9e81d8d90030915610e879`.

Scoring completed all **10,437 / 10,437** service-code cohorts: **1,255 supported** and **9,182 unsupported**. It scored every one of the **60,910,298** eligible observations in supported cohorts. Another **3,879,267** history-evaluable observations lacked sufficient training-provider support; together with insufficient-history observations, the explicit not-evaluable count is **68,774,025**. Scored plus not evaluable reconciles to the complete 129,684,323-observation population. **44,387,035 scored observations were not selected** for downstream seed workloads. The supervised scoring attempt took **1,523.67 seconds**, peaked at **2,990,489,600 bytes RSS** and sampled zero spill; **all 10,437 cohorts were newly computed**, with none reused. Score manifest: `83d06cbc2ac8eb4277e37c9f35a11f15cc42e62f505ac0a98f191dfd811c0c75`. These full-stage results supersede the earlier interrupted 38-cohort smoke check without rewriting its historical provenance.

A fresh aggregation of this feature manifest's rule-candidate files reproduces **73,466 persistent-growth windows / 16,324 billing NPIs** in the primary 2018–2023 period and **7,378 windows / 2,714 NPIs** in preliminary 2024. NPIs can occur in both periods. These are screening windows, not distinct reviewed cases or corroborated misconduct.

The earlier December attempt at `e77fb67` failed after 267.06 seconds with 67 completed buckets. Its original exception was not retained, so its cause is unresolved. It is not a confirmed memory failure. New diagnostics preserve stage attempts, worker metrics, partial coverage and named failures; the current feature build passed the formerly incomplete buckets.

All raw sources, derived tables, models and evidence remain in configured external storage. Git contains public method summaries and synthetic tests. The campaign retains the four-hour frozen allocation, four analytical threads, 2 GiB DuckDB memory, 20 GiB spill and supervised 8 GiB process-tree RSS ceiling. Resuming cannot reset that allocation.

At initial PR publication, the frozen campaign is still executing similarity analysis; community, assessment, evaluation and packaging stages are not yet complete. There is no accepted complete campaign manifest or reviewed investigative result. Terminal execution accounting will be appended without changing the source identity of these measurements.

## Issue disposition

The following 19 software deliverables are accepted for closing references. Their parent, activation and investigative boundaries remain explicit. Closing occurs when the PR is merged; this record does not mark the four remaining outcome issues complete.

| Issue | Implemented acceptance and evidence |
| --- | --- |
| #25 | Authorized scoped APIs, durable jobs, idempotent outbox dispatch and recovery; original children/predecessor are closed; API/job regressions and Linux CI pass. |
| #44 | Deployable private profile, original-evidence restore trace O01/A02 and optional exact-mapping Dagster analysis/completion adapter; real synthetic queue/daemon, cancellation and publication tests pass. Live hosting/configuration remains operator-qualified. |
| #46 | Monetary epic's two child software deliverables accepted with explicit deferred live activation under the conditional-work contract. |
| #47 | Approval-bound monetary policy and missing-context/pins/units blocked paths; signed adjustments retained. |
| #48 | Comparable monetary features and immutable policy evidence; diagnostic source amount, qualified exposure and benchmark difference remain distinct. |
| #49 | Conditional model experiment/evaluation children delivered; legacy fixture activation remains blocked and later qualified-source shadow ranking is separate. |
| #52 | Exact dated identity linkage, immutable authenticated review and explicit probabilistic-unavailable behavior; source-authoritative enrichment remains absent. |
| #73 | One-command local stack, persistent jobs/cases/exports, denied identities, failure recovery and compiled browser workflows; native Linux and macOS acceptance passed. |
| #78 | Closed frozen protocols, stage manifests, input/configuration/source/lock identities and explicit failed/blocked outcomes. |
| #79 | Complete out-of-core HCPCS qualification, original publisher locators, duplicate-grain handling and selected/excluded row conservation on the real source. |
| #80 | Pinned dated reference interpretation, exact identity/role/program/date checks and explicit insufficient clinical/history/benchmark coverage. |
| #81 | Complete count features, persistent-growth hypotheses and directed observed-role edges; real complete feature build measured above. |
| #82 | Training-only transforms, pinned models, complete bounded scoring, exact resumable cohorts and related-NPI/time holdout tests. Documented groups require trusted curator attestations; partial coverage and unqualified NPI fallback remain explicit. |
| #83 | Descriptive similarity with exact selected observation/family/month scope, frozen preprocessing, deterministic membership/noise and empty/over-budget handling. |
| #84 | Complete declared one-hop observed neighborhoods, isolated seeds, original directed edges, full endpoint strengths/boundaries, graph limits and reproducible stability analysis. |
| #85 | Member-specific corroboration and two authenticated reviewers; isolated billing roles preserved, servicing-only roles respected and cluster credibility gates retained. |
| #86 | Global observable benchmark grouping, future-known exclusion, fair train-relative ranking, frozen review workload and related-provider yield deduplication. Each member keeps its own reviewer quorum; missing evaluation support retains shadow status. |
| #87 | Immutable evidence, independently reconstructed graphs, original source-cell coordinates/values, complete retained ancestry and atomic publication/case retention. |
| #88 | Whole-cluster authorization, separate similarity/observed graph views, native case review, independent second review, material-change invalidation and pinned exports; UI/API/browser checks pass. |

Original story commits and baseline verification remain in `TRYHARDER_01.md` through `TRYHARDER_12.md` and the earlier epic records. The later fixes preserve those histories. [Conditional acceptance](1210_CONDITIONAL.md) records the explicit software exception while #43 remains open for its pilot outcome; dependency links and live activation gates are retained.

## Remaining outcome gates

- **#43 / #45:** actual publication-bound pilot receipts, overlapping five-user full-source benchmark, isolated restoration/trigger receipts and genuine independent investigator evaluation remain unqualified. Synthetic service checks do not establish pilot acceptance.
- **#77 / #89:** no new case or credible cluster has yet met the conduct-specific corroboration and independent-review rubric. An anomaly, current exclusion match or known-case reconstruction cannot satisfy that goal. Campaign accounting must report completed, unsupported and blocked scopes without turning missing work into a negative finding.
- Qualified ownership/control records, clinical service-family comparability, historical exclusion/reinstatement/waiver coverage and at least five independently observable held-out case groups are not supplied by the available source files. Monetary and probabilistic linkage activation remain deferred; shadow rankings are not model promotion.

The [conditional acceptance record](1210_CONDITIONAL.md) retains separate live activation requirements and prior implementation commits; [the execution plan](../plan/1210_OPEN_ISSUES.md) records the work packages. Independent review findings about checkpoint trust, execution cleanup, graph/evidence replay, benchmark leakage, signed ownership provenance and related-provider yield accounting were fixed and rechecked before the PR. No unresolved substantive code-review findings remain.
