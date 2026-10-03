# Iteration 07: R001 rule registry and exact evaluation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Explainable persistent released-line growth signals.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Detection Engine](../design/DETECTION_ENGINE.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 06.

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

### Task 1: Registry and configuration resolution

**Files:**
- Create: `src/fiscal_sentry/detection/registry.py`.
- Test: `tests/unit/detection/test_registry.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: rule identifier and validated thresholds.
- Produces: `resolve_rule(rule_id: str, config: dict[str, object]) -> dict[str, object]` — immutable rule/config contract and hash.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_config_changes_identity_and_rejects_unknown_fields` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert resolve_rule('R001', config_a)['config_hash'] != resolve_rule('R001', config_b)['config_hash']
with pytest.raises(ValueError):
    resolve_rule('R001', {'unknown_threshold': 1})
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/detection/test_registry.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create detection/contracts.py defining evaluation outcome and candidate fields from the detailed design. Validate capability requirements, feature version, subject role, unit and missingness behavior. R001 defaults are six baseline months, three scoring months, strict 4x ratio and minimum 100 lines.

- [x] **Step 4: Run `python -m pytest tests/unit/detection/test_registry.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `R01 configuration basis`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 07 registry and configuration resolution`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Exact nine-month evaluator

**Files:**
- Create: `src/fiscal_sentry/detection/growth.py`.
- Test: `tests/unit/detection/test_growth.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: qualified observed month values and resolved R001.
- Produces: `evaluate_growth(months: dict[str, int], end_month: str, rule: dict[str, object]) -> dict[str, object]` — outcome, exact trigger, priority factors and evidence row references.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_strict_boundary_missing_month_and_half_median` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert evaluate_growth(window_100, '2018-09', rule)['outcome'] == 'completed_without_signals'
assert evaluate_growth(window_101, '2018-09', rule)['outcome'] == 'completed_with_signals'
assert evaluate_growth(missing_month, '2018-09', rule)['outcome'] == 'not_evaluable'
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/detection/test_growth.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Fixtures use baseline [20,22,24,26,28,30] and scores [100,120,150] or [101,120,150]. Add zero-median and .5-median cases; use exact arithmetic. Define evaluate_rule_snapshot(feature_manifest, context) -> dict in detection/batch.py; conserve subject/code/end-month outcomes, group windows by stable lead family and never use unqualified money for ordering.

- [x] **Step 4: Run `python -m pytest tests/unit/detection/test_growth.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `R01/R02/R03`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 07 exact nine-month evaluator`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
