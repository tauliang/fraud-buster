# Fraud Buster gap closure implementation plan

> **For agentic workers:** Use `superpowers:executing-plans` for implementation, or `superpowers:subagent-driven-development` if selected at execution time. Complete the checkboxes task by task. This document authorizes no execution by itself.

**Goal:** Finish the real-data search, deliver reproducible individual and cluster investigation packets, and close as many evidence and evaluation gaps as public sources permit.

**Architecture:** Retain the existing immutable-artifact pipeline and case system. Add durable work-unit checkpoints and complete the original exact-code baseline while researching reference evidence separately. Qualified new references create a separate enriched protocol; known-case evaluation, new-lead discovery and authenticated human review remain separate evidence channels.

**Tech stack:** Existing Python 3.12, DuckDB/Parquet/PyArrow, scikit-learn 1.7.2, NetworkX 3.6, Dagster, PostgreSQL, FastAPI and React/Cytoscape. No new modeling framework is required.

**Spec:** [Evidence-led investigation design](../../design/TRYHARDER_INVESTIGATION.md), supplemented by the decisions in this plan. Existing thresholds remain binding.

**Status:** Proposed follow-up, October 22, 2026. Planning only; no new production run, reference download or fraud finding is claimed.

## Baseline and attainable outcomes

The [real-data record](../../investigations/tryharder/README.md) documents 238,015,729 source rows, 229,765,307 selected rows and 129,684,323 provider/code/month observations. Of those observations, 64,789,565 have sufficient history. The sustained-growth screen found 73,466 primary-period windows across 16,324 providers. Qualification and feature construction completed. The later operational check stopped deliberately after 38 scored cohorts and 758,648 observations; full scoring and graph execution remain unfinished.

There are three distinct deliverables:

1. **Automatic delivery:** completed search accounting, a ranked shortlist of up to 20 distinct provider/entity leads, up to 10 relationship dossiers, and complete review/control packets. Every entry includes exact source cells, suspected mechanism, observed relationships, uncertainty and benign-explanation checks. Fewer supported candidates are acceptable; filling the list is not a fraud threshold.
2. **Evidence-dependent delivery:** independently corroborated standalone leads, and potentially a credible cluster. The cluster requirement remains at least three distinct NPIs, relevant connectivity, at least three observed months, at least two individually corroborated members, stability/hub checks and independent review.
3. **Evaluation-dependent delivery:** a defensible comparison with the deterministic baseline and a promotion decision. More computation cannot replace missing reference history, suitable known cases or two actual independent reviewers.

Implementation completion, search completion, supported leads, credible clusters and model promotion get separate statuses. A completed investigation with no sufficiently supported concern is a valid report; the positive identification goal remains unmet.

## Delivery approach

A baseline-first sequence produces searched-population evidence soonest but leaves interpretation gaps. An evidence-first sequence improves context before scoring but can stall on inaccessible historical records. Use a combined sequence: fix restartability and evaluation boundaries first, complete the existing baseline, and collect reference evidence in parallel. Keep baseline and enriched results separately versioned so later context does not silently change an earlier experiment.

| Iteration | Deliverable | Depends on | Can finish automatically? |
| --- | --- | --- | --- |
| 1 | Frozen method, fair ranking and benchmark/discovery separation | Existing implementation | Yes |
| 2 | Durable cohort resume, hard resource enforcement and metrics | 1 | Yes |
| 3 | Complete original baseline scoring and scoped graph search | 2 | Yes, within measured resource limits |
| 4 | Dated code, identity and organization reference inventory | 1 | Ingestion yes; disputed interpretation remains unresolved |
| 5 | Qualified exclusion, reinstatement and waiver intervals | 4 | Partially; missing historical records stay missing |
| 6 | Global, observable, entity-disjoint known-case benchmark | 1, 4 | Research and checks yes; verified facts and source availability constrain completion |
| 7 | Standalone provider and control dossiers in existing cases | 1, 2, scoring outputs from 3 | Yes |
| 8 | Enriched run and frozen review workload | 3–7 | Yes; no automatic credibility promotion |
| 9 | Independent review, comparisons and promotion decision | 6–8 | Workflow yes; actual independent decisions require reviewers |
| 10 | Deployment validation, coverage closure and final report | Engineering checks throughout; final report after 8/9 | Engineering yes; report retains unresolved evidence gates |

Iterations 4–6 can proceed during the long run in iteration 3. Iteration 7 can use verified baseline score outputs without waiting for new references or completion of unrelated graph scopes. Human review can begin on pinned baseline packets while benchmark research remains incomplete; model promotion still requires the full benchmark and evaluation gates. Iteration 10's test work starts immediately rather than waiting for reference research. Use one commit for each iteration's cohesive deliverable, with verification and source identities recorded.

## Global constraints

- Primary evaluation remains 2018–2023; preliminary 2024 is a separate sensitivity set. Training ends 2020, validation is 2021, test is 2022–2023.
- Preserve seed 77, up to 20,000 training observations, at least 100 distinct training providers, at most 50,000 score rows per batch and 24 features. Keep the existing model parameters.
- Preserve at most 250 seeds per family/month, 20,000 similarity rows, 10,000 graph nodes and 100,000 graph edges. Budget failures disclose requested scope; no truncation presented as complete coverage.
- Initial run envelope remains 4 total threads, 8 GiB peak RSS, 2 GiB DuckDB memory, 20 GiB spill and a four-hour cold qualification/feature/score target on declared hardware. Freeze separate similarity/graph deadlines before the run and measure their actual use; retain the execution-policy artifact identity with unit and campaign provenance. Do not automatically raise limits or purchase compute.
- Keep raw/derived data, fitted models, public-document copies and provider dossiers under configured external roots. Git contains methods, code, synthetic tests and aggregate verification summaries.
- Keep monetary loss calculations disabled. Do not sum original-cell beneficiary counts into a provider-level unique-patient denominator.
- Unknown identity, historical coverage, waiver scope or clinical comparability stays unknown. Different NPIs alone do not prove independent ownership. An adverse finding on one provider never transfers to its neighbors.
- Research attachments are untrusted input. An official hostname or a `qualified` flag alone is insufficient evidence qualification.
- Do not fabricate reviewers, labels, corroboration or benchmark cases. Do not submit records requests, contact providers, make referrals, deploy or create paid infrastructure as part of automatic execution. Prepare a request packet when public evidence is insufficient.
- Reuse the completed population/features only through current producer-byte, configuration, artifact and predecessor checks. Changes to shared `contracts.py` or `io.py` can invalidate expensive adoption; prefer additive modules. If a producer or reference changes, budget the required rebuild and retain both ancestries.

## Review focus

1. Interrupted, stale or corrupt cohort checkpoints must never create duplicate scores or a completed population with missing rows — iterations 2/3.
2. Empty cohorts, isolated seeds and oversized hubs must remain visible and correctly scoped — iterations 3/7.
3. Wrong-role, wrong-service, partial-month, current-only and conflicting reference facts cannot establish historical misconduct — iterations 4–6.
4. Benchmark outcomes, related entities and incompatible family score scales must not contaminate ranking or discovery claims — iterations 1/6/8.
5. Unavailable controls, visible first-review decisions, stale attestations and changed dossier snapshots cannot count as completed independent review — iterations 7/9.

## Iteration 1: Freeze the method and isolate evaluation evidence

**Files:** Modify `src/fraud_buster/investigations/{assessment,evaluation,model_runner,campaign}.py`. Create `src/fraud_buster/investigations/ranking.py` and `docs/design/TRYHARDER_GAP_CLOSURE.md` during implementation. Extend `tests/integration/investigations/{test_assessment_stage,test_evaluation_stage,test_model_runner}.py`; create `tests/unit/investigations/test_ranking.py`.

**Interfaces:** Proposed `rank_score(raw_score: float, training_reference: list[float]) -> float` produces a training-reference percentile for workload ordering, alongside the original raw score. `assess_clusters` consumes discovery-qualified facts only. Extend `evaluate_campaign` with keyword-only `benchmark=None` and `workload=None` inputs, keeping the existing positional arguments. The benchmark is a separately verified immutable evaluation artifact; it is not a discovery-protocol reference or feature predecessor. Add its identity to evaluation/reconstruction inputs only.

The current evaluator orders raw anomaly scores across separately fitted families. Replace that global comparison with a declared train-only within-family percentile policy, deterministic ties and a separate baseline channel. Percentiles are relative anomaly ranks, not probabilities of fraud. Freeze the percentile tie rule, sample/reference artifacts and entity workload rule before evaluated ranking.

The current assessment path includes all `case_benchmark` facts as corroboration. Known-case reconstructions may retain documented verdicts, but their packets must be labeled as reconstructions and excluded from novel-discovery yield. Held-out verdicts cannot appear in discovery features, selection, assessments or initial blinded packets. New discovery envelopes omit case-kind benchmark references; keep legacy embedded-case manifests immutable and label their use reconstruction-only. Changing an evaluation-only benchmark must leave the discovery protocol and stage identities unchanged; changing an actual discovery reference must still invalidate affected stages. Existing inspected results remain development/descriptive evidence; do not retrospectively call them a pristine holdout.

- [ ] **RED:** Add `test_heldout_verdict_cannot_change_discovery` asserting unchanged feature/selection/discovery IDs when a held-out verdict changes. Add `test_cross_family_ranking_uses_train_reference` where a higher raw score has a lower within-family percentile, plus deterministic ties and future-row invariance.
- [ ] **Implement:** Freeze method/reference identities, separate evidence channels, persist train-reference ranking artifacts and label retrospective reconstruction explicitly. Do not alter fraud thresholds.
- [ ] **GREEN:** Run the three integration modules above and `python -m pytest tests/unit/investigations/test_ranking.py -q`; require unchanged discovery output under verdict mutation and unchanged ranking references under future-data mutation.
- [ ] **Acceptance:** No held-out outcome controls discovery; global review ordering is comparable under the declared policy; raw and normalized ranks remain auditable.
- [ ] **Commit:** `fix: isolate benchmark outcomes and freeze investigation ranking`.

## Iteration 2: Resume completed cohorts and enforce execution budgets

**Files:** Create `src/fraud_buster/investigations/checkpoints.py`. Modify `src/fraud_buster/investigations/{model_runner,selections,campaign,execution}.py`; extend `tests/integration/investigations/{test_model_runner,test_campaign}.py` and `tests/unit/investigations/test_execution.py`; create `tests/unit/investigations/test_checkpoints.py`.

**Interfaces:** Proposed `load_unit(key: dict[str, object], settings: dict[str, object]) -> dict[str, object] | None` and `commit_unit(key: dict[str, object], result: dict[str, object], settings: dict[str, object]) -> dict[str, object]`. Use a closed unit schema keyed by protocol/config identity, stage, family/month where applicable, all predecessor IDs, source transform, model-lock identity and execution-policy hash. Results retain every artifact descriptor, denominator count, training/ranking reference and sensitivity result. Publish a unit checkpoint atomically only after hash verification.

Use an execution supervisor in `execution.py` to terminate numerical/graph workers at a frozen deadline or RSS limit, including child-process memory. The current DuckDB interrupt does not stop arbitrary sklearn or NetworkX work. Keep one monotonic campaign deadline; resumes consume a recorded allocation rather than silently resetting it forever. Bound BLAS and child/model threads within the total allocation. Preserve completed units on interruption and restart only incomplete/corrupt units.

- [ ] **RED:** Interrupt after the first completed family; assert resume performs zero fit/score calls for it and matches uninterrupted scores, training references, sensitivity counts and selections. Test changed parents/locks/config, corrupt artifacts, concurrent writers and a stalled numerical worker.
- [ ] **Implement:** Durable family checkpoints, atomic indexes, bounded selection persistence, supervised cancellation and named deadline/RSS/SQL/spill failures. Persist actual elapsed time, peak RSS, spill, and unit counts in artifacts/coverage metrics.
- [ ] **GREEN:** Run the checkpoint/execution unit modules and model/campaign integration modules; require deterministic resume equivalence and bounded cancellation without a complete stage manifest.
- [ ] **Acceptance:** Every expected family is scored or explicitly unsupported; scored plus unsupported/insufficient-history accounting reconciles to the feature population. The earlier 38-cohort smoke artifacts are not reused without equivalent verified checkpoint metadata.
- [ ] **Commit:** `feat: resume investigation cohorts within measured execution budgets`.

## Iteration 3: Finish the original baseline and relationship search

**Files:** Modify `src/fraud_buster/investigations/{similarity,communities,graph_stability,campaign}.py`; extend `tests/integration/investigations/{test_communities,test_similarity_stage,test_campaign}.py` and `tests/unit/investigations/test_similarity.py`. Update `docs/runbooks/tryharder-investigation.md` and `docs/investigations/tryharder/README.md` with measured results.

**Interfaces:** Each family/month work unit uses iteration 2 checkpoints. The parent stage retains an expected-unit inventory and attempted/completed/unsupported/blocked/failed counts. Restore the preceding two chronological family memberships on graph resume, including gap handling. Successful child results have their own exact declared scope; they never stand in for a complete national run.

Insert requested seed nodes even when no role edges exist. Keep self-loops as source context, retain original directed edges and complete one-hop boundaries. Distinguish a valid empty selection, a missing trained transform, an isolated provider and a budget-blocked neighborhood. Continue independent cohorts after a scope-specific budget block, retaining diagnostics; the aggregate remains blocked unless all required scope is satisfied. Do not add an ambiguous generic partial-success state or lower graph limits to get a positive result.

- [ ] **RED:** Add isolated-seed, empty-matrix, self-loop-only, oversized-first-cohort and interrupted-three-month-history tests. Assert resumed stability equals uninterrupted stability and later independent cohorts are still accounted for after a blocked cohort.
- [ ] **Implement:** Cohort checkpoints, explicit outcomes and stable resume history; add filter pushdown/batching only when a measured query profile justifies it and output-equivalence tests pass.
- [ ] **GREEN:** Run the named graph/similarity/campaign tests. Perform a separately labeled size-stratified operational pilot covering a large cohort, sparse cohort, missing-transform cohort and interruption/resume. This is a preflight, not the primary result.
- [ ] **Acceptance:** Run the full baseline through the CLI with committed code and a frozen external envelope. Reconcile all 64,789,565 history-eligible observations into scored or named unsupported outcomes; reconcile all 64,894,758 insufficient-history observations separately. Account for every declared family/month graph/similarity unit. No elective smoke-test stop counts as completion. A real resource miss produces a measured failure report and a specific optimization or compute proposal. Report a checkpoint-assisted run as warm/resumed execution; old separate qualification/feature timings cannot be presented as a newly measured cold run.
- [ ] **Commit:** `feat: complete resumable baseline investigation search`; retain real run manifests outside Git and aggregate results in the report.

## Iteration 4: Qualify dated code and provider reference data

**Files:** Create `src/fraud_buster/investigations/reference_contracts.py`, `reference_acquisition.py` and `entity_groups.py`. Modify `src/fraud_buster/investigations/references.py`; extend `tests/integration/investigations/{test_references,test_features}.py`; create `tests/unit/investigations/test_entity_groups.py` and `test_reference_acquisition.py`.

**Interfaces:** Proposed `qualify_reference(records: list[dict[str, object]], source: dict[str, object]) -> dict[str, object]` emits qualified facts, rejected/unknown records and a coverage ledger. `build_entity_groups(facts: list[dict[str, object]], as_of: str) -> dict[str, object]` emits versioned NPI groups and their relationship evidence. Required provenance: artifact hash, official URL, publisher release, retrieval/known date, effective interval, role/program/service scope, extraction span, match basis and qualification rule.

Evaluate dated CMS code references and RBCS as candidate service groupings. RBCS is built around Medicare Part B services; its applicability to these Medicaid codes and intended comparisons must be established rather than assumed. Uncovered codes retain exact-code descriptive peers. Report mapping coverage by distinct codes, selected cells, eligible observations and review selections; reject overlapping effective mappings that multiply cells. Current taxonomy, NPPES addresses and enumeration dates are context, not historical licensure, ownership or clinical equivalence.

Use exact NPI identity observations and documented control/ownership to form related-entity groups. Same address/name is only a research clue. Disputed or missing control relationships stay unresolved. Preserve a provenance-backed group identity for benchmark splitting, workload deduplication and sensitivity analysis. Add only specific verified official hosts/path policies to acquisition and authority checks; `data.cms.gov` is not currently in the reference authority allowlist. Cache verified artifacts, cap retries and keep source outages from blocking the exact-code baseline.

An ownership relationship qualifies only with an attestation from the operator's trusted reference curator. Set `FRAUD_BUSTER_REFERENCE_CURATOR_PUBLIC_KEY` to that curator's Ed25519 PEM public key. The curator signs the canonical JSON from `ownership_attestation_payload` and places the lowercase hex signature in the record's `curator_signature`. That signature attests both official origin and the meaning and scope of the relationship. It binds the exact citation URL, document digest and length, cited bytes and offsets, known date, and the relationship fields. The stored document digest verifies local byte custody. The grouping artifact retains the signed payload, signature, and trusted key fingerprint. Without a verified attestation the relationship remains unqualified.

- [ ] **RED:** Test duplicate and overlapping mappings, code-year gaps, current facts used in past periods, unsupported hosts/redirects, same-address non-merging, documented related-NPI grouping and conflicting relationships.
- [ ] **Implement:** Source registry, bounded acquisition/cache, closed fact schemas and qualification reports. Existing downloaded enrollment data may add context only after its visible grain and dates qualify; it is not independent misconduct evidence.
- [ ] **GREEN:** Run the reference/feature integration modules and the new entity/acquisition unit modules; require row conservation and reproducible group IDs.
- [ ] **Acceptance:** Every accepted mapping/group has a reproducible citation and date policy. Unknown coverage is quantified. Code grouping does not automatically become a clinically adjusted Medicaid peer benchmark.
- [ ] **Commit:** `feat: qualify dated service and provider reference evidence`.

## Iteration 5: Reconstruct usable exclusion intervals and record historical gaps

**Files:** Create `src/fraud_buster/investigations/exclusion_history.py`. Modify `src/fraud_buster/investigations/{references,assessment}.py`; extend `tests/integration/investigations/test_references.py` and `tests/unit/investigations/test_assessment.py`.

**Interfaces:** Proposed `qualify_intervals(facts: list[dict[str, object]], coverage: dict[str, object]) -> dict[str, object]` emits effective intervals, scoped waivers, conflicting/ambiguous facts and explicit history coverage. Qualification must be derived from records and continuity evidence, not a caller-supplied `history_coverage` string.

Acquire available official exclusion/reinstatement supplements, waiver records and notices. OIG says its archive retains only the previous 12 months; do not promise that it reconstructs the 2018–2023 search period. Keep the current snapshot as present-day context. A null end date in a current record does not prove uninterrupted historical exclusion. Store event dates, publication dates and first-known dates separately, with partial-month and reinstatement semantics explicit.

- [ ] **RED:** Test reinstatement/re-exclusion gaps, conflicting notices, scoped waivers, missing baseline months, partial-month boundaries, unusable identity and current-only records falsely claiming continuous history. Assert no wrong-program/role corroboration and no row multiplication.
- [ ] **Implement:** Reconcile authoritative intervals and expose `known`, `unknown`, `boundary_ambiguous`, `conflicting` and `unusable_identity`. Prepare a precise external-records request packet for missing years; do not send it automatically.
- [ ] **GREEN:** Run the named reference/assessment modules; require historical corroboration to fail closed while current-context displays remain available.
- [ ] **Acceptance:** Publish coverage by year/program/role and list unsupported historical claims. This task can finish with a documented source shortfall; the underlying historical-evidence gap remains open.
- [ ] **Commit:** `feat: qualify exclusion history and explicit coverage gaps`.

## Iteration 6: Freeze one observable known-case benchmark

**Files:** Modify `src/fraud_buster/investigations/{benchmarks,references,evaluation}.py`; use `entity_groups.py` from iteration 4. Extend `tests/unit/investigations/{test_boundary_guards,test_investigation_evaluation}.py` and `tests/integration/investigations/{test_references,test_evaluation_stage}.py`.

**Interfaces:** Separate per-record qualification from global splitting: proposed `freeze_benchmark(cases: list[dict[str, object]], observability: list[dict[str, object]], entity_groups: dict[str, object], seed: int) -> dict[str, object]`. Produce one immutable roster over all reference files, eligibility/exclusion reasons, evidence spans and related-entity development/test assignment. Freeze independently of anomaly rankings before an evaluated campaign. Per-file `qualify_cases` no longer assigns development/test splits; only this global function does.

Research 10–20 candidate public cases through DOJ, OIG and state Medicaid enforcement sources, using documented final dispositions and exact NPI linkage. Charges or a settlement without an established fraud outcome do not meet the current positive-case rubric. A document merely containing an NPI is insufficient: require evidence linking that identity, the adjudicated conduct, role, dates and services. Multi-document linkage needs an explicit chain; name similarity alone cannot complete it.

Current code splits each case file independently and tests observability using billing NPI/month only. Replace that with one entity-disjoint split after source-level observability checks. A primary billing-ranker case needs applicable billing identity, qualified service scope, conduct-period overlap, evaluable feature history and the declared minimum peer support. Distinguish any partial-month reconstruction context from full-month facts required for corroboration. Servicing-only cases may support a separate graph-role reconstruction, but do not inflate the billing-model held-out denominator. Deduplicate shared cases, documents and related entities.

- [ ] **RED:** Test one NPI across multiple files, related NPIs crossing splits, duplicated proceedings, wrong-service conduct, servicing-only identity, inadequate history and post-ranking replacement of an unobservable held-out case.
- [ ] **Implement:** Global qualification/split and a sealed evaluation artifact boundary. Later outcomes may label retrospective evaluation; they cannot become then-known features or novel-discovery corroboration. Prior exposed results remain development evidence.
- [ ] **GREEN:** Run all four named modules; mutate score values and assert the benchmark roster/split stays unchanged. Require zero entity overlap.
- [ ] **Acceptance:** Seek at least five eligible, observable, independent held-out case groups under the unchanged rubric. If fewer exist publicly, report the exact qualifying count and shortfalls; broad promotion stays blocked. Prepare missing-document requests without sending them.
- [ ] **Commit:** `fix: freeze global observable entity-disjoint case benchmarks`.

## Iteration 7: Make every selected provider and control reviewable

**Files:** Create `src/fraud_buster/investigations/workload.py`, `provider_evidence.py`, `src/fraud_buster/cases/provider_cases.py`, `src/fraud_buster/api/provider_routes.py` and `migrations/012_provider_dossiers.sql`. Modify `investigations/{evaluation,evidence,publication,campaign}.py`, `cases/{commands,service,exports,export_worker,cluster_cases}.py`, `storage/retention.py`, API route registration and `web/src/features/{cases/CaseWorkspace,clusters/MemberReview}.tsx`. Add unit/integration tests alongside these modules and extend `web/e2e/clusters.spec.ts`.

**Interfaces:** Proposed `freeze_workload(features: dict[str, object], scores: dict[str, object], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` returns an immutable selection artifact plus `selection_hash`, before dossier availability is known. `package_provider_window(selection: dict[str, object], inputs: list[dict[str, object]], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces a pinned `dossier_kind='provider_window'` bundle. Keep observed-community bundles distinct. `POST /v1/provider-cases` opens the existing native case workflow from a provider snapshot.

Source scope comes from selected observation IDs, explicit HCPCS/family membership, billing/servicing role and month, with retained history and publisher locators. It must not depend on an edge-derived code list. No fake signal or community ID is generated for an isolated provider. Add versioned optional provider evidence references and immutable catalog/pin/dependency tables while preserving legacy case/export hashes and authorization rules.

- [ ] **RED:** Test an isolated unflagged control and isolated high-ranked provider obtaining source-reconciled packets, a tampered code/month/role locator failing verification, whole-packet authorization, retention after rescore and unchanged legacy exports.
- [ ] **Implement:** Explicit provider origin, scoped evidence verification, native case pinning and review/export support. Freeze workload first; construct packets second; evaluation consumes both. This breaks the current community-availability dependency without inventing relationships.
- [ ] **GREEN:** Run provider/evaluation/publication/case/API tests plus frontend tests and the real browser flow from provider dossier to pinned case/export.
- [ ] **Acceptance:** Every selected top/baseline/borderline/control entry has a packet or a specific actionable evidence failure. Packet creation does not label a control benign. Successful scoped dossiers may be delivered while unrelated graph scopes remain blocked, with incomplete campaign coverage explicit.
- [ ] **Commit:** `feat: review standalone provider leads and controls in native cases`.

## Iteration 8: Run the enriched protocol and freeze its review set

**Files:** Modify `src/fraud_buster/investigations/{model_runner,evaluation,assessment,campaign}.py` and `workload.py`; extend model/campaign/evaluation integration tests. Update `docs/runbooks/tryharder-investigation.md` and the real-data record.

**Interfaces:** Consume qualified reference/group manifests and the separate evaluation benchmark artifact from 4–6. Produce a new frozen protocol and immutable stage/workload manifests. Retain separate exact-code baseline and enriched campaign identities; changes in mapping, source interpretation, feature producers or related-entity holdout require affected descendants to rebuild. After enriched feature construction and before evaluated ranking, recheck the fixed benchmark roster against the actual new feature/peer-support scope. Do not substitute new cases to repair a shortfall after seeing rankings.

Use related-entity-disjoint holdout where relationship evidence qualifies; later-known relationships may support conservative retrospective leakage checks but cannot be described as then-known predictive information; do not rename the current billing-NPI hash holdout as organization independence. Record unknown grouping coverage. Complete pre-pandemic and preliminary-2024 sensitivities separately. Compare declared mappings and score distributions without choosing thresholds from held-out results.

- [ ] **RED:** Test changed reference versions invalidating descendants, related groups staying together, temporal reference leakage, non-comparable raw family scores and control exclusion after deterministic flags. Require missing sensitivity support to remain explicit.
- [ ] **Implement:** Enriched execution, qualified group holdout and frozen review workload. Preserve 20 model-top entities, 20 baseline-top entities, 10 borderline and 10 random unflagged/evaluable controls, plus up to 10 cluster dossiers. The provider lists contain at most 60 distinct entities before overlap/deduplication; record actual unique counts and inclusion probabilities. Related-entity deduplication may reduce capacity; backfill deterministically where eligible support exists.
- [ ] **GREEN:** Run affected modules; execute the enriched campaign to completion or a measured named block. Verify every selected packet's source/feature/model/reference identities.
- [ ] **Acceptance:** Deliver the automatic shortlist and full frozen review set. Each item has an exact calculation, contextual/affected-member distinction, applicable independent facts if present, alternative explanations, remaining questions and reproducible source links. A shortlist is not a fraud finding or proof of model accuracy.
- [ ] **Commit:** `feat: execute versioned enriched investigation and review workloads`.

## Iteration 9: Independent review and evidence-based evaluation

**Files:** Modify `src/fraud_buster/cases/{commands,service,cluster_cases,provider_cases}.py`, `investigations/{assessment,evaluation}.py` and `web/src/features/clusters/MemberReview.tsx`. Create `migrations/013_independent_investigation_reviews.sql` for assignments and protected first-pass decisions. Extend case/assessment/evaluation unit and integration tests and reviewer browser workflows.

**Interfaces:** Both dossier origins use authenticated review events bound to selection hash, snapshot, provider/entity, role, month, mechanism, source cells and applicable independent facts. Enforce first-pass concealment in API authorization and protected decision storage, not just in UI rendering; ordinary case/event/export responses must not reveal the other pending decision. Keep those decisions concealed until both submit; conceal benchmark labels and ranking channel where practicable. Server attestations derive from recorded events, not caller-supplied identities or `verified` flags.

Prepare complete assignments and evidence packets automatically. Two real independent reviewers must supply their own assessments; two accounts controlled by one person, or two AI-generated opinions, do not establish independence. Use server-verified person identities/assignments from the configured identity authority; unknown identity independence is a failed prerequisite, not a caller-attested boolean. Preserve disagreements and their resolution. A later snapshot or material decision revision invalidates stale approvals and requires reassessment.

- [ ] **RED:** Test another reviewer's decision hidden before submission, same-person/two-account independence rejection where identity mapping is known, selected-month requirements for every disposition, stale selections, changed snapshots, withdrawals and unresolved disagreements.
- [ ] **Implement:** Independent first-pass workflow and deterministic signed event binding for provider and cluster cases. Require review completion across the frozen comparison strata, or an explicit incomplete evaluation; unavailable evidence cannot count as benign or completed.
- [ ] **GREEN:** Run case/assessment/evaluation suites and two-reviewer browser flows. No-review fixtures must remain provisional/shadow.
- [ ] **Acceptance:** Report per-stratum supported-concern yield, incremental model-only concerns, disagreement, review time, data-defect burden and missing evidence. Promotion requires the original held-out, leakage, sensitivity and equal-budget criteria; do not unconditionally promote or replace the current shadow guard with a weaker check. Known-case reconstructions are excluded from novel-discovery yield.
- [ ] **Commit:** `feat: complete independent investigation review and evaluation gates`.

## Iteration 10: Close verification gaps and publish the outcome record

**Files:** Extend `tests/integration/deployment/test_lifecycle.py`, `tests/integration/investigations/{test_features,test_cluster_publication}.py`, focused new tests and `.github/workflows/ci.yml` where required. Update `docs/implementation/TRYHARDER_12.md`, `docs/runbooks/tryharder-investigation.md` and `docs/investigations/tryharder/README.md`.

**Interfaces:** Produce `coverage`, container/browser acceptance logs and an immutable campaign findings record with separate engineering/search/evidence/promotion status. Aggregate reports in Git point to external manifest identities; they do not embed raw data or provider accusations.

- [ ] **RED:** Add meaningful branch tests for overlapping mappings, no selected population, altered source locators, contradictory graph evidence and failed artifact registration. Verify intended rejection reasons so an earlier unrelated exception cannot make the test pass. Diagnose context-manager branch instrumentation separately; do not hide branches or loosen gates.
- [ ] **Implement:** Fix verified defects and make coverage gates explicit: at least 80% statements and 80% branches for every new analytical module, plus at least 80% combined project coverage. Use a declared supported coverage/runtime version; document and reproduce any tool defect rather than claiming a nonexistent pass.
- [ ] **GREEN:** Run `python -m pytest --cov=fraud_buster --cov-branch --cov-report=json --cov-report=term-missing -q` in the locked environment with isolated PostgreSQL, then inspect each new module's statement and branch totals separately. Run `npm run coverage`, `npm run build` and `npm run e2e` under `web/`. Run `FRAUD_BUSTER_COMPOSE_ACCEPTANCE=1 python -m pytest tests/integration/deployment/test_lifecycle.py -q` with an available Docker engine and the locked browser runtime; a skip is not acceptance. Use the test's generated project and volumes only.
- [ ] **Acceptance:** All required local checks pass, including the previously skipped five container checks, or remain explicitly blocked with a reproducible platform reason. Final report lists population and cohort coverage, measured runtime/RSS/spill/hardware, reference and benchmark shortfalls, review completion, supported leads, credible clusters and model promotion separately. Mark only evidence-supported acceptance criteria complete; leave issue #77's identification outcome open if unmet.
- [ ] **Commit:** `test: verify investigation deployment coverage and outcome accounting`.

## What automation can close and what it cannot

| Work | Automatic completion | Residual dependency |
| --- | --- | --- |
| Resume, full scoring, graph accounting, packet construction, tests | Yes, subject to measured resources | A real budget/platform failure needs a specific remedy |
| Public reference discovery, downloads, extraction, date/identity checks | Yes for accessible sources | Unavailable documents, disputed linkage or unsupported clinical meaning |
| Known-case roster and split | Automatic processing and reproducible exclusions | Five eligible observable held-out groups cannot be guaranteed |
| Historical exclusion reconstruction | Only for documented, sufficiently covered intervals | Missing 2018–2023 records and waiver/applicability questions |
| Reviewer assignments, blind views, event integrity and report generation | Yes | Two independent authenticated human decisions |
| Credible lead/cluster or model promotion | Rules can be evaluated automatically after evidence arrives | The evidence may not support a positive result |

If all public sources have been searched and a dependency remains unavailable, produce a request packet specifying missing fields, years, identities, expected use and the exact blocked criterion. Continue qualified engineering/research work without waiting. Do not infer that missing evidence means no fraud, or that unusual activity proves fraud.

## Verified source leads and their limits

- [CMS RBCS methodology](https://data.cms.gov/sites/default/files/2024-10/2024%20RBCS%20Final%20Report.pdf) and [dataset landing page](https://data.cms.gov/provider-summary-by-type-of-service/provider-service-classifications/restructured-betos-classification-system): candidate dated service classifications. Medicare-oriented grouping needs explicit applicability/coverage assessment for this Medicaid analysis; a later release is not then-known historical information.
- [CMS NPPES data dissemination](https://www.cms.gov/medicare/regulations-guidance/administrative-simplification/data-dissemination): provider identity context. Snapshot dates and factual scope govern use; identity observations are not conduct evidence. The [download portal](https://download.cms.gov/nppes/NPI_Files.html) returned a maintenance notice during planning, so acquisition must tolerate outages.
- [OIG LEIE downloads and supplements](https://oig.hhs.gov/exclusions/leie-database-supplement-downloads/): active exclusions, monthly exclusions/reinstatements and an archive OIG describes as covering the prior 12 months. Current files remove reinstated entities. These sources alone do not establish complete 2018–2023 intervals.
- [DOJ healthcare enforcement case summaries](https://www.justice.gov/criminal/criminal-fraud/health-care-fraud-unit/2026-national-hcf-case-summaries) and official case-specific attachments: research leads, not automatically positive labels. Qualification still requires the original disposition, exact identity linkage and observable conduct scope.

## Execution handoff

First implement iterations 1 and 2, verify interruption/resume, then launch iteration 3 through the existing `fraud-buster investigate --config <external-envelope>` interface. Research iterations 4–6 alongside that run. Start deployment checks early. Finish the provider/control path before freezing review assignments. Preserve named blocks and qualified provisional output whenever external evidence or independent review is unavailable.
