# Conditional Supervised Investigation Ranking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Train an evidence-labeled investigation-priority model only when independent labels support a defensible held-out evaluation.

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

## Iteration 13: Evidence-labeled supervised prioritization

**Depends on:** 9, 11 and 12; independently qualified labels.

**Files:**
- Create: `src/fraud_buster/investigations/labels.py`, `src/fraud_buster/investigations/supervised.py`.
- Modify: `src/fraud_buster/investigations/contracts.py`, `campaign.py` with explicit `labels` and `supervised` stage payloads; preserve older manifests.
- Create: `tests/integration/investigations/test_supervised.py`.

**Interfaces:**
- `qualify_labels(review_manifest: dict[str, object], references: dict[str, object], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `labels`, `payload.observations`, `payload.split`, `payload.support`.
- `fit_supervised_ranker(features: dict[str, object], labels: dict[str, object], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `supervised`, `payload.model_artifact`, `payload.transform_artifact`, `payload.score_partitions`, `payload.support`, `payload.promotion`, and `review_priority_score` per eligible observation. It returns a named blocked result before fitting when label support is inadequate.

- [ ] **Step 1 — Write failing tests:** Construct labeled windows, source documents and review events in the test module. `test_model_flags_and_unreviewed_cases_cannot_become_labels` rejects pseudo-labels and unlabeled negatives. `test_labels_are_window_mechanism_specific` does not label all of a provider's years from a single conduct event. `test_entity_time_overlap_or_weak_label_support_blocks_fit` requires >=100 positive and >=100 explained independent entity groups, with >=20 of each in a later entity-disjoint held-out test and disjoint validation. `test_supervised_pipeline_uses_train_only_transforms_and_no_random_early_stop_split` compares transform hashes and estimator settings. `test_score_is_review_priority_not_fraud_probability` checks the output contract and selection-bias disclosure.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_supervised.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Import only independently supported review labels with source evidence, conduct/mechanism dates, reviewer attribution and verified entity-group IDs. Related-entity grouping uses verified organizational relationships, not an assumption that all role co-occurrence means common control. Keep unknown relationships disclosed. Freeze ordered, disjoint train/validation/test groups before threshold selection. Use the design's exact HistGradientBoostingClassifier settings, <=100,000 labeled training observations, deterministic sampling/group weights and early_stopping=False. Report review-priority ranking, sampled-label bias, held-out fixed-budget yield, coverage and incremental corroborated discoveries; retain unlabeled rows separately. Run in shadow until it meets the existing promotion gate. Do not delay iterations 1–12 waiting for this label set.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_supervised.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_13.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: add evidence gated supervised investigation ranking"`.

## Conditional acceptance

A test of the blocked state is not evidence that a trained fraud model exists. If the required label set is unavailable, deliver label coverage/reasons and leave live supervised activation blocked; the unsupervised and deterministic investigation campaign remains usable. If support is sufficient, add real held-out results and a reviewed promotion decision before exposing the ranker as an active prioritization channel. Re-run the campaign with a new protocol/model version and preserve previous cases and evidence.
