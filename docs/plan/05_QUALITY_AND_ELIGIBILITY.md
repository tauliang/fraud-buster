# Iteration 05: Quality ledger and capability eligibility Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Disjoint quality populations and enforceable analysis gates.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Pipeline Execution](../design/PIPELINE_EXECUTION.md), [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 04.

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

### Task 1: Quality checks and duplicate-grain diagnostics

**Files:**
- Create: `src/fiscal_sentry/quality/ledger.py`.
- Test: `tests/unit/quality/test_ledger.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: typed cells and capability policy.
- Produces: `build_ledger(rows, capability: str, policy: dict[str, object]) -> dict[str, object]` — primary exclusion counts, overlapping flags and row-set manifests.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_primary_exclusions_reconcile` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
ledger = build_ledger(overlapping_flag_rows, 'count_history', policy)
assert ledger['input_rows'] == ledger['selected_rows'] + sum(ledger['primary_exclusions'].values())
assert ledger['duplicate_grain_resolved'] is False
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/quality/test_ledger.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Fixture includes one row carrying three flags, valid rows and repeated spending-grain rows. Test exact category precedence, no silent deduplication, preserved enrollment repetitions, count/null/suppression checks and failed checks reported as failed. Implement NPI format/placeholder/check-digit categories over distinct identifiers; independently verified synthetic examples are fixtures.

- [x] **Step 4: Run `python -m pytest tests/unit/quality/test_ledger.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `Q02/Q03/Q04`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 05 quality checks and duplicate-grain diagnostics`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Capability decision service

**Files:**
- Create: `src/fiscal_sentry/quality/eligibility.py`.
- Test: `tests/unit/quality/test_eligibility.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: ledger, check outcomes, references and approved policy.
- Produces: `evaluate_capability(capability: str, metrics: dict[str, object], policy: dict[str, object]) -> dict[str, object]` — available/exploratory/blocked with reasons and scope.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_amount_uncertainty_does_not_block_counts` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert evaluate_capability('count_history', good_counts_bad_money, policy)['status'] == 'available'
assert evaluate_capability('monetary_comparison', good_counts_bad_money, policy)['status'] == 'blocked'
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/quality/test_eligibility.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Test unknown reference matches, structural check failure, unavailable reviewer-approved policy and cohort-filter attempts to bypass gates. Store immutable quality/capability results in catalog; expose source issue artifacts separately from anomaly candidates.

- [x] **Step 4: Run `python -m pytest tests/unit/quality/test_eligibility.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `Q01`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 05 capability decision service`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [x] Both task suites and impacted predecessor checks pass with recorded results.
- [x] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [x] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [x] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
