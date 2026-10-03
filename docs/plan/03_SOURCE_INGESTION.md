# Iteration 03: Verified source registration and downloads Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reusable verified HHS source revisions with safe transfer recovery.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Pipeline Execution](../design/PIPELINE_EXECUTION.md), [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 02.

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

### Task 1: Local imports and adapter contracts

**Files:**
- Create: `src/fiscal_sentry/ingestion/importer.py`.
- Test: `tests/integration/ingestion/test_local_import.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: pinned source manifest, configured HHS_DATA_ROOT and catalog.
- Produces: `import_local(source: dict[str, object], settings: dict[str, object], connection) -> dict[str, object]` — registered revision with verified schema mapping.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_local_import_blocks_renamed_required_column` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = import_local(renamed_column_source, settings, db)
assert result['state'] == 'contract_blocked'
assert result['registered'] is False
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/ingestion/test_local_import.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create versioned mappings under config/adapters/ for HCPCS, NDC, enrollment and revoked sources based on the actual pinned Parquet schemas. Define required names/types, known additive-column policy and source dates. Test matched size/hash, corrupt bytes, missing field and repeated import without copying raw data.

- [x] **Step 4: Run `python -m pytest tests/integration/ingestion/test_local_import.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `D03`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 03 local imports and adapter contracts`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Bounded transfer and resume

**Files:**
- Create: `src/fiscal_sentry/ingestion/downloads.py`.
- Test: `tests/integration/ingestion/test_downloads.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: allowlisted HTTPS metadata and transfer bounds.
- Produces: `fetch_source(source: dict[str, object], settings: dict[str, object]) -> dict[str, object]` — verified staged artifact or durable failure status.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_ignored_range_never_appends_full_object` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = fetch_source(range_ignored_source, settings)
assert result['observed_bytes'] == expected_bytes
assert result['observed_sha256'] == expected_hash
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/ingestion/test_downloads.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Use a local controlled HTTP fixture to simulate a server ignoring Range, changed ETag, 429, 5xx and permanent 4xx. HTTPS/host validation is tested separately from transport fixture injection. Five-attempt transient retry, 2-second exponential start, 60-second cap with jitter; verify whole-object integrity. Persist attempts and reject unallowlisted redirects.

- [x] **Step 4: Run `python -m pytest tests/integration/ingestion/test_downloads.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `D02 transfer integrity`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 03 bounded transfer and resume`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
