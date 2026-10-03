# Iteration 14: Dependency invalidation, backfills and recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Historical corrections can be rebuilt without rewriting cases.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Pipeline Execution](../design/PIPELINE_EXECUTION.md), [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 13.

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

### Task 1: Versioned invalidation planning

**Files:**
- Create: `src/fiscal_sentry/pipelines/invalidation.py`.
- Test: `tests/unit/pipelines/test_invalidation.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: revision/reference/policy differences and asset dependency graph.
- Produces: `plan_backfill(old_manifest: dict[str, object], new_manifest: dict[str, object], dependencies: dict[str, object]) -> dict[str, object]` — affected partitions,rolling windows/models and reuse plan.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_historical_month_and_reference_changes_invalidate_dependents` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
plan = plan_backfill(old, corrected_month, dependencies)
assert expected_rolling_windows <= set(plan['growth_windows'])
assert trained_model_id in plan['models_to_reevaluate']
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/pipelines/test_invalidation.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Fixture changes one historical month used by a model and several nine-month windows; another changes only references. Compare logical summaries after full replacement-file scan, not label-only append. Reuse only matching verified fingerprints. Build private backfill outputs, report candidate differences and retain old evidence.

- [x] **Step 4: Run `python -m pytest tests/unit/pipelines/test_invalidation.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `D02/R02/P02`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 14 versioned invalidation planning`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Run reconciliation and reference-aware cleanup

**Files:**
- Create: `src/fiscal_sentry/jobs/reconcile.py`.
- Test: `tests/integration/jobs/test_reconcile.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: catalog, Dagster state, leases and completion manifests.
- Produces: `reconcile_run(connection, run_id: str, executor_state: dict[str, object], artifacts: dict[str, object]) -> dict[str, object]` — resume-publication/retry/failure decision with fenced ownership.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_lost_ack_and_referenced_artifact_retention` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert reconcile_run(db, run_id, submitted_without_ack, complete_outputs)['action'] == 'attach_existing'
assert referenced_bundle_id not in garbage_collection_candidates(db, inventory)
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/jobs/test_reconcile.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create storage/retention.py with garbage_collection_candidates(connection, inventory) -> list[str]. Test lease expiry, stale writer fencing, complete orphan publication, incomplete scratch, cancellation before/after commit and recheck before deletion. Seven-day staging default; no age-only deletion of evidence.

- [x] **Step 4: Run `python -m pytest tests/integration/jobs/test_reconcile.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `P01/P02/P03/O01 retention`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 14 run reconciliation and reference-aware cleanup`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [x] Both task suites and impacted predecessor checks pass with recorded results.
- [x] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [x] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [x] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
