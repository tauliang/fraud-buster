# Iteration 04: Physical row lineage and typed facts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deterministic original-grain facts retaining all source values.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Data Model](../design/DATA_MODEL.md), [Pipeline Execution](../design/PIPELINE_EXECUTION.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 03.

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

### Task 1: Deterministic physical row reader

**Files:**
- Create: `src/fiscal_sentry/curation/reader.py`.
- Test: `tests/unit/curation/test_reader.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: verified Parquet revision.
- Produces: `read_located_batches(path: Path, revision_id: str) -> Iterator[RecordBatch]` — batches with revision,row-group,row-in-group and global ordinal.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_identical_rows_keep_distinct_locators` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
rows = collect(read_located_batches(two_group_file, revision_id))
assert len({r['source_row_id'] for r in rows}) == 2
assert rows[0]['payload'] == rows[1]['payload']
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/curation/test_reader.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Use deterministic Parquet row-group order before filtering; collect is a test helper defined in this test file. Fixture has one identical payload in each of two row groups. Test batch-size invariance, retry invariance and empty groups without unordered SQL row_number().

- [x] **Step 4: Run `python -m pytest tests/unit/curation/test_reader.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `D01`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 04 deterministic physical row reader`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Normalization without destructive repair

**Files:**
- Create: `src/fiscal_sentry/curation/normalize.py`.
- Test: `tests/unit/curation/test_normalize.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: located original fields and source-specific policy.
- Produces: `normalize_cell(dataset: str, row: dict[str, object], policy: dict[str, object]) -> dict[str, object]` — normalized cell, preserved originals and flags.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_normalization_preserves_raw_and_unknown` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
cell = normalize_cell('ndc', malformed_row, policy)
assert cell['ndc_raw'] == malformed_row['ndc']
assert cell['product_status'] == 'unvalidated'
assert cell['amount_decimal'] is None
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/curation/test_normalize.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Fixture uses ambiguous NDC, blank identifier and nonfinite amount. Test identifier trimming without padding, sentinel dates, malformed month, negative adjustments and decimal tie rounding away from zero including negative ties. Create source-specific normalization modules rather than one growing conditional function; write typed Parquet with row conservation.

- [ ] **Step 4: Run `python -m pytest tests/unit/curation/test_normalize.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `Q03 normalization basis`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 04 normalization without destructive repair`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
