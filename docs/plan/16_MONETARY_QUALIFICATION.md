# Iteration 16: Conditional monetary cohorts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Approved population-specific monetary comparisons with preserved source semantics.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Pipeline Execution](../design/PIPELINE_EXECUTION.md), [Detection Engine](../design/DETECTION_ENGINE.md), [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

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

### Task 1: Approval-bound monetary policies

**Files:**
- Create: `src/fiscal_sentry/quality/monetary_policy.py`.
- Test: `tests/unit/quality/test_monetary_policy.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: authoritative payment meaning, adjustments/context,scope and reviewer evidence.
- Produces: `qualify_monetary_policy(policy: dict[str, object], evidence: dict[str, object]) -> dict[str, object]` — approved version or explicit blocked reasons.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_trimming_extremes_alone_cannot_qualify_money` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert qualify_monetary_policy(trim_only_policy, evidence)['status'] == 'blocked'
assert qualify_monetary_policy(missing_program_context, evidence)['status'] == 'blocked'
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/quality/test_monetary_policy.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Start only after documented external prerequisites exist; otherwise deliver/test the blocked-state path and defer live activation. Require units/payer/state/context as needed by the chosen comparison; the current public schema can remain insufficient. Preserve originals, negative adjustments and all exclusions; never combine HCPCS/NDC totals.

- [ ] **Step 4: Run `python -m pytest tests/unit/quality/test_monetary_policy.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `Q01 monetary extension`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 16 approval-bound monetary policies`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Comparable monetary feature and evidence

**Files:**
- Create: `src/fiscal_sentry/features/monetary.py`.
- Test: `tests/unit/features/test_monetary.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: approved qualified cohort and comparable denominator.
- Produces: `build_monetary_features(input_manifest: dict[str, object], context: dict[str, object]) -> dict[str, object]` — qualified_observed_exposure feature/evidence or blocked output.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_metric_class_and_population_are_explicit` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = build_monetary_features(approved_fixture, run_context)
assert result['metric_class'] == 'qualified_observed_exposure'
assert result['confirmed_improper_payment'] is None
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/features/test_monetary.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Use synthetic qualified fixtures independent of unresolved live data. Define the first specific peer/rate rule in a reviewed versioned policy before implementing it; if no justified peer denominator exists, do not invent a default. Record source amount vs benchmark difference separately and show policy in UI/export.

- [ ] **Step 4: Run `python -m pytest tests/unit/features/test_monetary.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `E01/Q01 extension`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 16 comparable monetary feature and evidence`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
