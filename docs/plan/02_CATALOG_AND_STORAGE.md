# Iteration 02: Operational catalog and artifact storage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Transactional provenance records and immutable artifact access.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 01.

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

### Task 1: Catalog migrations and revision repository

**Files:**
- Create: `src/fiscal_sentry/catalog/revisions.py`.
- Test: `tests/integration/catalog/test_revisions.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: database connection and validated revision.
- Produces: `register_revision(connection, payload: dict[str, object]) -> dict[str, object]` — registered revision or matching existing revision.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_revision_identity_ignores_release_label` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
first = register_revision(db, revision_a)
assert register_revision(db, same_bytes_new_label)['revision_id'] == first['revision_id']
assert register_revision(db, changed_bytes_same_label)['revision_id'] != first['revision_id']
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/catalog/test_revisions.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create migrations/001_catalog.sql for dataset_revision, artifact, pipeline_run, snapshot, snapshot_channel, quality_result and capability_result. Fixtures use one dataset, two artifact hashes and varied labels; preserve observation metadata separately without mutating original provenance. Enforce unique keys/foreign keys and reject registration lacking verified integrity.

- [x] **Step 4: Run `python -m pytest tests/integration/catalog/test_revisions.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `D02`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 02 catalog migrations and revision repository`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Immutable local artifact repository

**Files:**
- Create: `src/fiscal_sentry/storage/artifacts.py`.
- Test: `tests/unit/storage/test_artifacts.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: closed staging file and SHA-256.
- Produces: `commit_artifact(staged_path: Path, root: Path, expected_hash: str) -> dict[str, object]` — immutable content-addressed URI/hash/bytes manifest.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_artifact_hash_mismatch_preserves_prior_object` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
with pytest.raises(ValueError):
    commit_artifact(changed_file, artifact_root, original_hash)
assert original_object.read_bytes() == original_bytes
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/storage/test_artifacts.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Implement same-filesystem atomic staging completion, hash verification, bounded reads and safe path resolution. Test attempts to escape the configured root, a repeated matching object and a collision with different bytes. Add verify_artifact(manifest: dict[str, object]) -> bool; object-store support comes in iteration 15.

- [x] **Step 4: Run `python -m pytest tests/unit/storage/test_artifacts.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `E02 storage basis`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 02 immutable local artifact repository`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [x] Both task suites and impacted predecessor checks pass with recorded results.
- [x] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [x] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [x] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.

Acceptance evidence: [Epic 02 implementation record](../implementation/EPIC02.md).
