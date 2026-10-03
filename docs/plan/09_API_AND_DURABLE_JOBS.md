# Iteration 09: Authorized APIs and durable asynchronous jobs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Scoped reads, idempotent requests and bounded analytical queries.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Api And Case Service](../design/API_AND_CASE_SERVICE.md), [Deployment And Operations](../design/DEPLOYMENT_AND_OPERATIONS.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 08.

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

### Task 1: Read API and authentication boundary

**Files:**
- Create: `src/fiscal_sentry/api/app.py`.
- Test: `tests/integration/api/test_reads.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: catalog/evidence/query services and validated auth settings.
- Produces: `create_app(settings: dict[str, object], services: dict[str, object]) -> FastAPI` — /v1 dataset,quality,signal,provider and run endpoints.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_unauthorized_snapshot_and_changed_cursor` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert client.get(unauthorized_signal_url).status_code == 403
assert client.get(changed_filter_cursor_url).status_code == 400
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/api/test_reads.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create api/read_routes.py to register the read routes; api/app.py owns create_app. Add api/auth.py validating issuer/audience/expiry and dataset/cohort scope; no actor identity from bodies. Implement signed snapshot/filter-bound cursors, 1–100 lead limits, decimal strings and safe error envelopes. Test expired/invalid audience tokens, unknown/null values and snapshot stability across activation.

- [x] **Step 4: Run `python -m pytest tests/integration/api/test_reads.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `A02`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 09 read api and authentication boundary`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Outbox submission and bounded query jobs

**Files:**
- Create: `src/fiscal_sentry/jobs/requests.py`.
- Test: `tests/integration/jobs/test_requests.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: authorized resolved analysis/query request.
- Produces: `accept_request(connection, principal: dict[str, object], key: str, body: dict[str, object]) -> dict[str, object]` — durable request ID and original idempotent response.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_idempotency_dispatch_and_query_bounds` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert accept_request(db, actor, key, body)['request_id'] == accept_request(db, actor, key, body)['request_id']
with pytest.raises(IdempotencyConflict):
    accept_request(db, actor, key, changed_body)
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/jobs/test_requests.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Add migrations/003_requests_outbox.sql for analysis_request, outbox and bounded query-job records, jobs/dispatcher.py, jobs/query_worker.py and API write routes. Lease/ack dispatch with deterministic Dagster run key; reconcile lost acknowledgments. Registered templates only: 60-second execution, 10,000 rows and 100 MiB output as upper pilot defaults. Test repeated dispatch, browser disconnect, cancellation boundaries, SQL injection parameters and denied result retrieval.

- [ ] **Step 4: Run `python -m pytest tests/integration/jobs/test_requests.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `A01/P01/O02`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 09 outbox submission and bounded query jobs`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
