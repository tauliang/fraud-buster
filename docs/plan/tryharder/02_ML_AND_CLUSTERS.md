# ML and Credible Cluster Analysis Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add qualified anomaly models, relationship communities and falsifiable cluster assessment.

**Architecture:** Extend the existing immutable artifact and case infrastructure with closed, source-qualified investigation stages. Keep pipeline manifests and external Parquet artifacts separate from catalog/review state. Earlier stages remain useful when later ML or graph capabilities are blocked.

**Tech Stack:** Python 3.12, Pydantic, PyArrow/Parquet, DuckDB/dbt, PostgreSQL, Dagster; scikit-learn 1.7.2 and NetworkX 3.6 in the optional model lock; existing FastAPI and React/Cytoscape for delivery.

**Spec:** [Investigation and cluster design](../../design/TRYHARDER_INVESTIGATION.md). Also read [the execution overview](README.md), [existing execution contracts](../EXECUTION_CONTRACT.md), and [issue #77](https://github.com/tauliang/fraud-buster/issues/77).

## Global Constraints

- Python 3.12; existing optional scikit-learn 1.7.2 lock; NetworkX 3.6 added only to the optional model environment.
- Full HCPCS source baseline: 238,015,729 cells; primary evaluation 2018–2023; preliminary 2024 reported separately.
- Whole-build envelope: 4 threads, 8 GiB peak RSS, DuckDB 2 GiB, spill 20 GiB; four-hour cold population-pass target, measured before claiming success.
- At most 24 features; train at most 20,000 sampled observations per peer cohort, with >=100 distinct training providers; score all eligible observations in <=50,000-row batches.
- Descriptive HDBSCAN input <=20,000 observations; graph neighborhoods <=10,000 nodes and <=100,000 edges. Over-budget stages return blocked results, never apparently complete truncations.
- Canonical protocol/model/source identities and original publisher coordinates are retained. Failed partitions, unknown intervals, missing months and unreviewed labels never become clean zeros.
- Credible cluster policy: >=3 distinct resolved NPIs, relevant connections and >=3 observed months, stability Jaccard >=0.60, and >=2 individually corroborated potential-fraud concerns; independent review required. No guilt by association.
- Model scores, membership strength, similarity and density are not fraud probabilities. Monetary losses and restricted-data conclusions remain unavailable.
- Every stage uses the closed InvestigationManifest contract from iteration 1; every artifact uses existing ArtifactManifest. New interfaces below accept/return JSON-compatible dict[str, object] manifests unless otherwise specified.
- Existing fixture-only model APIs remain blocked for live data. Add a qualified live boundary; never weaken the existing gate.

## Review Focus

1. Duplicate visible grains split across publisher row groups: resolve at full-grain partitions, conserve originals (iteration 2).
2. Historical reference gaps, reinstatement and future actions: unknown stays unknown, no join multiplication or hindsight leakage (iterations 3, 5).
3. Large billing hubs and same-NPI role aliases: no manufactured connected fraud cluster, no hidden graph truncation (iterations 7, 8).
4. Biased labels or known cases reused in tuning/evaluation: held-out/entity separation and unlabeled controls are explicit (iteration 9).
5. Corrupt model/evidence bytes and unauthorized cluster members: fail or deny without leaking members or replacing prior case evidence (iterations 5, 10, 11).

Paths marked Create are proposed files; paths marked Modify already exist. Synthetic fixture construction belongs in each named test module or its explicitly listed conftest. Do not depend on undeclared fixture helpers. Use the named contracts and exact payload fields, not new ad-hoc envelopes.

---

## Iteration 5: Qualified live anomaly models and complete batch scoring

**Depends on:** 4.

**Files:**
- Create: `src/fraud_buster/investigations/model_runner.py`, `src/fraud_buster/investigations/sampling.py`.
- Preserve: `src/fraud_buster/models/experiments.py` and its fixture-only live block.
- Create: `tests/integration/investigations/test_model_runner.py`.
- Modify: `requirements/models.in`, `requirements/models.lock` to add NetworkX 3.6 without upgrading scikit-learn 1.7.2.

**Interfaces:**
- `fit_score_population(features: dict[str, object], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `scores`, `model_artifacts`, `score_partitions` and `selection`.
- Models consume only qualified feature partitions, never raw reference labels or arbitrary client artifacts. Selection records all scores and why each seed entered or was not selected.

- [ ] **Step 1 — Write failing tests:** Construct deterministic training/validation/test Parquet and trusted manifests in `tmp_path`, including an extreme future row, related-NPI group, reordered feature schema and corrupt model bytes. `test_future_rows_cannot_fit_transform_or_reference_distribution` compares training transform hashes before/after future changes. `test_all_eligible_rows_are_scored_not_only_training_sample` verifies score coverage through multiple forced batches. `test_model_loader_refuses_untrusted_or_corrupt_artifacts` fails before deserialization. `test_fixture_live_activation_remains_blocked` exercises the existing fixture API. `test_training_support_shortfall_is_explicit` checks <100 distinct providers.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_model_runner.py tests/unit/models -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Implement deterministic stratified sampling, train-only preprocessing, Isolation Forest and optional LOF settings exactly from the design. Persist sampling probabilities, entity/temporal split, schema, transform/model/lock hashes and trusted source lineage. Fit <=20,000 observations per cohort; score all eligible later windows in <=50,000 batches. Maintain separate temporal-continuation and unseen-entity evaluations. Use -score_samples as a ranking score; no assumed fraud percentage. Union deterministic and model-only ranked seeds under the design's 250-seed cap with stable ties/backfill and complete unselected counts. Preserve output/member lineage for explanations. Runtime optional dependency versions must match the lock.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_model_runner.py tests/unit/models -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_05.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: add qualified live anomaly ranking"`.

## Iteration 6: Descriptive feature-similarity clusters

**Depends on:** 5.

**Files:**
- Create: `src/fraud_buster/investigations/similarity.py`.
- Create: `tests/unit/investigations/test_similarity.py`.

**Interfaces:**
- `cluster_similarity(scores: dict[str, object], features: dict[str, object], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `similarity`, `payload.memberships` and exact cohort scope.
- Membership rows contain observation_id, similarity_group_id, noise flag and membership strength; no inferred provider relationship.

- [ ] **Step 1 — Write failing tests:** Build arrays/manifests in the test module with dense ordinary peers, outliers, repeated identities and >20,000 rows. `test_similarity_is_not_relationship_or_fraud` asserts only descriptive membership fields and a retained noise label. `test_oversized_similarity_cohort_is_blocked` requires blocked rather than silent downsampling. `test_same_inputs_have_stable_hashed_group_membership` compares canonical sorted membership sets; raw integer cluster labels are not stable public identities.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/unit/investigations/test_similarity.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Use frozen preprocessing and sklearn HDBSCAN min_cluster_size=5/min_samples=5/EOM on the declared candidate cohort. Do not assume an out-of-sample predict API. Refit descriptive memberships per observed window without refitting training transforms. Treat membership strength as density membership only; retain -1 noise and duplicate/feature coverage flags. Persist deterministic group identities and all input/parameter hashes. Keep this evidence separate from observed relationship connectivity.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/unit/investigations/test_similarity.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_06.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: add descriptive provider similarity clusters"`.

## Iteration 7: Observed graph neighborhoods and stable relationship communities

**Depends on:** 4 and 5.

**Files:**
- Create: `src/fraud_buster/investigations/communities.py`, `src/fraud_buster/investigations/graph_stability.py`.
- Create: `tests/integration/investigations/test_communities.py`.

**Interfaces:**
- `discover_communities(features: dict[str, object], scores: dict[str, object], references: dict[str, object], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `communities`, `graphs`, `memberships`, `stability`.
- Graph descriptors record seed set, service/time scope, complete declared one-hop neighborhoods, original directed edges, analytical view and external-degree boundary counts.

- [ ] **Step 1 — Write failing tests:** Define synthetic month/role edge tables for one legitimate high-degree billing hub, a stable small group, unrelated same-address providers, same-NPI roles and an oversized neighborhood. `test_hub_and_role_aliases_do_not_manufacture_fraud_members` checks distinct identities and hub sensitivity. `test_requested_neighborhood_never_silently_truncates` checks >10,000 nodes or >100,000 edges gives blocked status with requested counts. `test_actual_edges_and_external_degree_are_retained` checks boundary totals and no ownership inference. `test_stability_matches_members_not_arbitrary_cluster_labels` uses permuted community labels across months.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_communities.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Extract all nodes/edges in the design's declared candidate neighborhood with out-of-core SQL; preserve global degree summaries. Build the normalized undirected analytical view while retaining directed source facts. Run sorted, seeded NetworkX Louvain, seeds 77/78/79 and resolutions 0.5/1.0/2.0. Match memberships by Jaccard; record three-month persistence, >=0.60 stability and hub-removed sensitivity separately from evidence credibility. A hub-centered group can retain concern only through the independent central-mechanism/member evidence specified in the design; disappearance after hub removal alone is not a fraud or innocence decision. Keep sparse/noise/unconnected and over-budget results explicit. Shared address, single-node aliases and similarity groups cannot supply credible relationship edges.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_communities.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_07.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: discover scoped provider relationship communities"`.

## Iteration 8: Hypothesis-led cluster assessment and member-level corroboration

**Depends on:** 3, 6 and 7.

**Files:**
- Create: `src/fraud_buster/investigations/assessment.py`.
- Create: `tests/unit/investigations/test_assessment.py`.

**Interfaces:**
- `assess_clusters(communities: dict[str, object], similarity: dict[str, object], features: dict[str, object], references: dict[str, object], reviews: dict[str, object] | None, protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `assessments`, `clusters`, `member_assessments`.
- Each assessment stores exploratory/provisional/corroborated-concern/credible-cluster status, reasons, affected versus contextual members, hypothesis ID, external fact links and explanation checks. Missing verified reviews cannot produce credible status.

- [ ] **Step 1 — Write failing tests:** Construct complete dictionaries using iteration 1 schemas. `test_dense_group_without_independent_conduct_evidence_is_not_credible` fails any density-only promotion. `test_one_excluded_member_does_not_taint_neighbors` permits only the supported member concern. `test_similarity_or_shared_address_does_not_supply_connectivity` rejects inferred relationships. `test_credible_cluster_requires_two_qualifying_members_and_distinct_review` checks 3 NPIs/3 months, stability, source evidence, >=2 independently corroborated members and maker-checker review. `test_future_or_reinstated_action_cannot_corroborate_prior_period` tests role/date boundaries.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/unit/investigations/test_assessment.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Apply the exact credibility checklist from the design; preserve every failed prerequisite and do not average it into a risk score. Treat multiple model/volume flags as correlated signals, not independent evidence. Each member needs a suspected mechanism, exact facts, applicable independent corroboration and benign-explanation checks to qualify. Review records must name distinct authenticated reviewers and immutable case-event/evidence references. Without them, output provisional assessments. Reassessment after iteration 11 reviews creates a new snapshot, never changes old labels in place.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/unit/investigations/test_assessment.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_08.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: assess corroborated potential fraud clusters"`.

## Iteration 9: Frozen-budget evaluation and explicit model promotion

**Depends on:** 4, 5 and 8.

**Files:**
- Create: `src/fraud_buster/investigations/evaluation.py`.
- Reuse: `src/fraud_buster/models/evaluation.py` conventions without changing fixture-only selection semantics.
- Create: `tests/unit/investigations/test_evaluation.py`.

**Interfaces:**
- `evaluate_campaign(features: dict[str, object], scores: dict[str, object], assessments: dict[str, object], references: dict[str, object], reviews: dict[str, object] | None, protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `evaluation`, `metrics`, `promotion`.
- The protocol's review budget, benchmark split and sampling seed are frozen. Reviews carry explicit inclusion stratum/probability, identity group, conduct interval, disposition and reviewer evidence.

- [ ] **Step 1 — Write failing tests:** Create tiny reviewed selections with model-only new concerns, overlapping windows, unlabeled controls, a training case copied into test, missing reviewers and a later known fraud outcome. `test_training_cases_and_related_entities_cannot_leak_into_heldout_benchmark` rejects overlap. `test_unreviewed_controls_are_not_negative_labels` leaves precision/recall unavailable without a suitable standard. `test_promotion_requires_incremental_corroboration_and_no_lower_yield` checks fixed comparable budgets, extra supported lead and baseline yield. `test_insufficient_benchmark_or_reviews_keeps_model_shadow` requires experimental status and named reasons.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/unit/investigations/test_evaluation.py tests/unit/models -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Keep retrospective case reconstruction separate from historical detection simulation. Evaluate temporal continuation and entity-grouped splits separately. Deduplicate related windows for workload accounting, report per-stratum supported-concern yield, data defects, missing evidence, reviewer disagreement, review time and preliminary 2024 sensitivity. Compare model and deterministic channels at the same frozen budget. Require at least five eligible held-out benchmark cases, one additional independently corroborated model-only concern and supported-concern yield no lower than baseline for pilot promotion; state uncertainty and avoid statistical-superiority claims. No review or insufficient labels means no promotion, not manufactured negatives.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/unit/investigations/test_evaluation.py tests/unit/models -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_09.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: evaluate real investigation models without label leakage"`.
