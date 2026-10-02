# Iteration 17: Conditional anomaly model experiments Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Time-separated model evaluation against the deterministic rule baseline.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Detection Engine](../design/DETECTION_ENGINE.md), [Verification And Delivery](../design/VERIFICATION_AND_DELIVERY.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 15.

## Global Constraints

- Unknown, suppressed, blocked and failed results never appear as measured zeros.
- A pipeline retry cannot duplicate a signal or replace a review decision.
- Every case reads its pinned evidence version, including after a newer release is activated.
- Apply all seven invariants from the [detailed design](../design/README.md) and the shared execution contract.
- Paths below are proposed implementation files; none are claimed to exist yet. Tests use synthetic fixtures unless a separate full-source qualification step is named.

## Review Focus

- Invalid/missing input: reject it or return a named unavailable status; test in Task 1's input fixtures.
- Repeated execution: return stable identities or a recorded conflict; test in Task 2's retry fixture.
- Changed revisions or configuration: prevent stale reuse; test in Task 2's version-change fixture.
- Partial failure or inaccessible evidence: fail visibly without a clean-result claim; test in Task 2's failure fixture.
- Scope and provenance: retain authorized role/program/snapshot context; test in Task 1's scope fixture.

---

### Task 1: Reproducible training/scoring pipeline

**Files:**
- Create: `src/fiscal_sentry/models/experiments.py`.
- Test: `tests/unit/models/test_experiments.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: qualified features, chronological split and experiment config.
- Produces: `fit_and_score(training: dict[str, object], holdout: dict[str, object], config: dict[str, object]) -> dict[str, object]` — hashed model/transform artifact and holdout anomaly scores.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_holdout_does_not_fit_transforms` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = fit_and_score(training_fixture, extreme_holdout, model_config)
assert result['transform_fit_snapshot'] == training_fixture['snapshot_id']
assert result['score_field'] == 'anomaly_score'
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/models/test_experiments.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Introduce one scikit-learn baseline before a small PyOD comparison; lock optional dependencies separately from ingestion. Test feature-order drift rejection, same-seed determinism, changed config hash and later-action leakage exclusion. Preserve feature order/scaling/imputation/model lock and artifact hash.

- [ ] **Step 4: Run `python -m pytest tests/unit/models/test_experiments.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `E01/model temporal integrity`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 17 reproducible training/scoring pipeline`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Candidate-budget comparison and promotion record

**Files:**
- Create: `src/fiscal_sentry/models/evaluation.py`.
- Test: `tests/unit/models/test_evaluation.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: fixed-budget baseline/model outputs and reviewed outcomes.
- Produces: `compare_experiment(rule_results: dict[str, object], model_results: dict[str, object], reviews: dict[str, object]) -> dict[str, object]` — yield,burden,coverage,sensitivity and promotion recommendation.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_no_promotion_from_in_sample_score` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
report = compare_experiment(rule_results, model_results, no_holdout_reviews)
assert report['promotion_allowed'] is False
assert report['fraud_probability'] is None
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/models/test_evaluation.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Require improved review yield or justified new capability, tractable burden and sensitivity analysis before manual promotion. Model signals share evidence/case contracts, include unusual-feature/cohort explanation and do not alter case labels. Missing credible reviews means experimental status, not automatic production activation.

- [ ] **Step 4: Run `python -m pytest tests/unit/models/test_evaluation.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `review evaluation extension`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 17 candidate-budget comparison and promotion record`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
