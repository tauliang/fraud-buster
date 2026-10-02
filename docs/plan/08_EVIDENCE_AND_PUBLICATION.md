# Iteration 08: Evidence bundles and atomic publication Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Verified immutable signals readable without partial snapshots.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Detection Engine](../design/DETECTION_ENGINE.md), [Pipeline Execution](../design/PIPELINE_EXECUTION.md), [Data Model](../design/DATA_MODEL.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 07.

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

### Task 1: Recomputable evidence packaging

**Files:**
- Create: `src/fiscal_sentry/evidence/bundles.py`.
- Test: `tests/integration/evidence/test_bundles.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: candidate, full row-set references, sources and calculation versions.
- Produces: `package_evidence(candidate: dict[str, object], context: dict[str, object]) -> dict[str, object]` — complete hash-addressed bundle manifest.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_bundle_recomputes_trigger_and_rejects_tamper` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
bundle = package_evidence(candidate, run_context)
assert recompute(bundle)['trigger'] == candidate['trigger']
assert verify_bundle(tampered_bundle) is False
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/evidence/test_bundles.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Create evidence/verify.py with verify_bundle(manifest) -> bool and recompute(manifest) -> dict. Freeze exact inputs/quality/exhibits; cap preview at 1,000 rows while retaining full lineage. Exclude own hash from canonical manifest payload; hash every referenced file and record retention dependencies. Test missing file and truncated preview without truncated lineage.

- [ ] **Step 4: Run `python -m pytest tests/integration/evidence/test_bundles.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `E01/E02`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 08 recomputable evidence packaging`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Ready snapshot and compare-and-swap activation

**Files:**
- Create: `src/fiscal_sentry/catalog/publication.py`.
- Test: `tests/integration/catalog/test_publication.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: closed verified outputs and optional activation precondition.
- Produces: `publish_snapshot(connection, manifest: dict[str, object], channel: str | None, expected_generation: int | None) -> dict[str, object]` — ready snapshot, immutable signal index and activation result.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_crash_retry_and_stale_activation` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert publish_snapshot(db, manifest, 'pilot', old_generation)['activated'] is False
assert count_signals(db, manifest['snapshot_id']) == expected_signal_count
assert old_reader_result == old_expected_result
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/catalog/test_publication.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Add migrations/002_signals_evidence.sql for signal, evidence_bundle and rule_evaluation tables, with immutable payload checks, foreign keys and required indexes. Inject failures before and within transaction, repeat publication, and read old DuckDB concurrently. Hash mismatches on identical IDs fail rather than overwrite. Close writers before readiness; stage compact records if needed and activate readiness/pointer transactionally. Do not create cases automatically.

- [ ] **Step 4: Run `python -m pytest tests/integration/catalog/test_publication.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `P01/P02/P03`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 08 ready snapshot and compare-and-swap activation`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
