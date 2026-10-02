# Iteration 18: Conditional enriched entity linkage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reviewed uncertain links without inventing missing source NPIs.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Data Model](../design/DATA_MODEL.md), [Detection Engine](../design/DETECTION_ENGINE.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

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

### Task 1: Enriched reference linkage experiments

**Files:**
- Create: `src/fiscal_sentry/linkage/resolve.py`.
- Test: `tests/unit/linkage/test_resolve.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: dated names/addresses/independent attributes and exact-ID matches.
- Produces: `resolve_entities(records: list[dict[str, object]], config: dict[str, object]) -> dict[str, object]` — exact links,candidate links,uncertainty and blocked populations.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_npi_only_records_do_not_infer_missing_identity` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = resolve_entities(npi_only_records, config)
assert result['probabilistic_linkage_status'] == 'blocked'
assert result['invented_npis'] == []
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/linkage/test_resolve.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Enable Splink only when verified enriched attributes exist; exact usable NPI matching first. Test shared addresses, changed names, contradictory exact identifiers and observation-date provenance. Reference probabilistic candidate links separately from immutable source identifiers; no NPI backfill by guess.

- [ ] **Step 4: Run `python -m pytest tests/unit/linkage/test_resolve.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `Q03 linkage extension`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 18 enriched reference linkage experiments`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Human link adjudication and dependency invalidation

**Files:**
- Create: `src/fiscal_sentry/linkage/review.py`.
- Test: `tests/integration/linkage/test_review.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: authorized proposal/version/evidence and accept/reject decision.
- Produces: `record_link_decision(connection, actor: dict[str, object], proposal: dict[str, object], decision: dict[str, object]) -> dict[str, object]` — append-only decision and versioned identity view.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_link_review_does_not_rewrite_old_evidence` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
old_hash = stored_bundle_hash(db, case_id)
record_link_decision(db, reviewer, proposal, accept)
assert stored_bundle_hash(db, case_id) == old_hash
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/linkage/test_review.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Add a separate link-review table/migration and bounded UI. Decisions carry evidence/reasons and observation scope; changes invalidate dependent new analytics through iteration 14 without altering original facts or old cases. If enrichment is unavailable, ship the tested blocked path and defer candidate generation.

- [ ] **Step 4: Run `python -m pytest tests/integration/linkage/test_review.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `D02/E01/P02 extension`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 18 human link adjudication and dependency invalidation`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
