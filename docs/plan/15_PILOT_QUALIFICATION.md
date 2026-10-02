# Iteration 15: Deployment, restoration and evaluated pilot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A reproducible operational pilot with measured limits and review outcomes.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Deployment And Operations](../design/DEPLOYMENT_AND_OPERATIONS.md), [Verification And Delivery](../design/VERIFICATION_AND_DELIVERY.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 14.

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

### Task 1: Deployable services and restore verification

**Files:**
- Create: `src/fiscal_sentry/operations/restore.py`.
- Test: `tests/integration/operations/test_restore.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: database backup, artifact inventory and isolated target.
- Produces: `restore_inventory(backup_manifest: dict[str, object], target: dict[str, object]) -> dict[str, object]` — restored case/event/bundle integrity report.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_restored_case_opens_original_evidence` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
report = restore_inventory(backup_manifest, isolated_target)
assert report['missing_referenced_artifacts'] == []
assert report['case_hashes_match'] is True
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/operations/test_restore.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Create deploy/compose.yaml and Dockerfiles, startup validation, TLS/OIDC shared profile, private Dagster/DB networking and independent read-only raw/writable roots. Add object-storage adapter behind the artifact interface if shared hosting uses it; test completed manifest publication, cache verification and eviction safety. Back up database plus referenced inventory and rehearse restore.

- [ ] **Step 4: Run `python -m pytest tests/integration/operations/test_restore.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `O01/A02`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 15 deployable services and restore verification`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Full-source benchmark and investigator evaluation

**Files:**
- Create: `src/fiscal_sentry/operations/qualification.py`.
- Test: `tests/integration/operations/test_limits.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: pinned full sources, hardware/budgets and application endpoints.
- Produces: `qualify_pilot(manifest: dict[str, object], settings: dict[str, object]) -> dict[str, object]` — quality,performance,restore and reviewer acceptance report.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_query_budget_failure_is_explicit` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = run_over_budget_query()
assert result['state'] in {'failed', 'truncated'}
assert result['limit_reason'] is not None
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/operations/test_limits.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Create scripts/benchmark_pilot.py, scripts/qualify_sources.py and docs/runbooks/pilot.md during execution. Reproduce all four row/hash baselines, independent trigger checks, cold/warm scans and five-user p95 lookup latency during builds. Targets: <=2 seconds precomputed lookup p95 and <=4-hour full pipeline, explicitly record misses. Review 20–30 leads plus controls/borderline cases independently; report yield/agreement/time, not population fraud rate.

- [ ] **Step 4: Run `python -m pytest tests/integration/operations/test_limits.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `O02/full-source qualification`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 15 full-source benchmark and investigator evaluation`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
