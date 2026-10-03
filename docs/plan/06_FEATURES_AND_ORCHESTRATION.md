# Iteration 06: Count features and batch asset execution Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Qualified HCPCS monthly features with reproducible orchestration.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Pipeline Execution](../design/PIPELINE_EXECUTION.md), [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 05.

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

### Task 1: Qualified monthly count model

**Files:**
- Create: `src/fiscal_sentry/features/monthly.py`.
- Test: `tests/integration/features/test_monthly.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: qualified facts, capability record and resolved run context.
- Produces: `build_count_features(input_manifest: dict[str, object], context: dict[str, object]) -> dict[str, object]` — monthly feature and complete contributing-row manifests.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_features_preserve_missing_month_and_grain` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = build_count_features(sparse_month_input, run_context)
assert load_feature(result, '2018-02') is None
assert load_feature(result, '2018-01')['lines'] == 30
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/features/test_monthly.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Define dbt_project.yml, models/facts/hcpcs_qualified.sql, models/features/hcpcs_monthly.sql and models/schema.yml. Fixture has two servicing NPIs with 12 and 18 lines in January and no February; load_feature is a test helper. Sum qualified lines only; do not aggregate distinct beneficiaries. Persist source row sets and exclusions.

- [x] **Step 4: Run `python -m pytest tests/integration/features/test_monthly.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `R02 aggregation basis`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 06 qualified monthly count model`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Dagster assets with private build ownership

**Files:**
- Create: `src/fiscal_sentry/pipelines/assets.py`.
- Test: `tests/integration/pipelines/test_assets.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: pinned revision/reference/policy identities and private run root.
- Produces: `build_assets(resolved_inputs: dict[str, object], context: dict[str, object]) -> dict[str, object]` — validated asset manifests and execution state.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_separate_build_roots_and_failed_contract` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert root_for(run_a) != root_for(run_b)
result = build_assets(contract_failed_input, run_context)
assert result['features_built'] is False
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/pipelines/test_assets.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create pipelines/definitions.py, pipelines/dbt_runner.py and runtime/build_context.py. Serialize dbt writes per private DuckDB database; set four initial threads and explicit memory/spill ceilings. Test ownership fencing, downstream blocking and unrelated capability independence. Build the CLI command fiscal-sentry build --input-manifest PATH for the foundation/count chain.

- [x] **Step 4: Run `python -m pytest tests/integration/pipelines/test_assets.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `P02 execution basis/O02`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 06 dagster assets with private build ownership`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
