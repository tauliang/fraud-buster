# Iteration 10: Case review transactions and frozen exports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Audited human decisions with safe concurrency and second review.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Api And Case Service](../design/API_AND_CASE_SERVICE.md), [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 09.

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

### Task 1: Transactional case commands

**Files:**
- Create: `src/fiscal_sentry/cases/commands.py`.
- Test: `tests/integration/cases/test_commands.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: case command ID, expected version, actor and reason/evidence.
- Produces: `apply_command(connection, case_id: str, actor: dict[str, object], command: dict[str, object]) -> dict[str, object]` — new case version and append-only event or conflict.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_case_conflict_and_second_review_basis` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert apply_command(db, case_id, analyst_a, first_command)['version'] == 2
with pytest.raises(StaleVersion):
    apply_command(db, case_id, analyst_b, stale_command)
with pytest.raises(Forbidden):
    apply_command(db, case_id, submitter, self_approval)
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/cases/test_commands.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Add migrations/004_cases_events.sql for review_case, case_signal, review_event, review_approval and export_job, cases/service.py and cases/transitions.py. Encode all detailed-design transitions, independent disposition, assignment/role checks, idempotent command body hashes, approvals bound to material basis and invalidation after material edits. Notes increment version; corrections append events. Test C03 basis invalidation and repeat command without duplicate events.

- [x] **Step 4: Run `python -m pytest tests/integration/cases/test_commands.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `C01/C02/C03`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 10 transactional case commands`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Pinned case exports

**Files:**
- Create: `src/fiscal_sentry/cases/exports.py`.
- Test: `tests/integration/cases/test_exports.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: authorized case version and frozen analytical bundles.
- Produces: `request_export(connection, case_id: str, actor: dict[str, object], expected_version: int) -> dict[str, object]` — async export job pinned to version/event sequence.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_export_does_not_change_when_case_is_edited` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
job = request_export(db, case_id, analyst, 4)
append_note_after_request()
assert build_export(job)['case_version'] == 4
assert build_export(job)['last_event_sequence'] == pinned_sequence
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/cases/test_exports.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create cases/export_worker.py and API case/export routes. Include case events, source references, bundle manifests and file hashes. Test unauthorized download, unavailable bundle, repeated job and exact historical export after snapshot replacement. Readiness is not external dispatch; implement no messaging connector.

- [x] **Step 4: Run `python -m pytest tests/integration/cases/test_exports.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `C04/E02/A02`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 10 pinned case exports`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [x] Both task suites and impacted predecessor checks pass with recorded results.
- [x] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [x] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [x] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
