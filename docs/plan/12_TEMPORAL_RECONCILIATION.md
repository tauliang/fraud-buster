# Iteration 12: Reference observations and R002 status context Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Role-aware temporal exhibits without inflated activity or backdated labels.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Data Model](../design/DATA_MODEL.md), [Pipeline Execution](../design/PIPELINE_EXECUTION.md), [Detection Engine](../design/DETECTION_ENGINE.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 11.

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

### Task 1: Interpretable interval and status mapping

**Files:**
- Create: `src/fiscal_sentry/references/temporal.py`.
- Test: `tests/unit/references/test_temporal.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: role/NPI, monthly interval, dated enrollment/action references.
- Produces: `match_month(subject: dict[str, object], month: str, references: list[dict[str, object]], policy: dict[str, object]) -> dict[str, object]` — coverage/conflict/boundary/history outcome and matching locators.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_overlap_cardinality_boundary_and_later_action` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert match_month(subject, '2020-02', duplicate_segments, policy)['source_cell_multiplier'] == 1
assert match_month(subject, '2020-02', midmonth_action, policy)['temporal_status'] == 'boundary_ambiguity'
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/references/test_temporal.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create references/adapters.py and versioned config/status-mappings/. Exact source strings need reviewed semantic mapping; unknown/sentinel dates stay uninterpretable. Test inclusive-end conversion overflow, contradictory statuses, absent state, missing matches and a 2026 action for 2020 activity. No direct expanding fact join.

- [x] **Step 4: Run `python -m pytest tests/unit/references/test_temporal.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `T01/T02`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 12 interpretable interval and status mapping`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: R002 evaluator and dated exhibits

**Files:**
- Create: `src/fiscal_sentry/detection/status.py`.
- Test: `tests/unit/detection/test_status.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: interpreted match and reviewed category selection.
- Produces: `evaluate_status(match: dict[str, object], rule: dict[str, object]) -> dict[str, object]` — contextual evaluation/candidate or blocked policy result.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_absence_and_later_action_do_not_allege_improper_payment` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert evaluate_status(no_public_match, rule)['candidate'] is None
assert evaluate_status(later_action_only, rule)['candidate'] is None
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/detection/test_status.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Register R002 and package action/enrollment source locators and scope with evidence. No policy mapping means blocked capability, not a fabricated mapping. Add provider timeline and status queue views preserving Medicare/Medicaid distinction, boundary ambiguity and reference observation date; do not compute loss.

- [x] **Step 4: Run `python -m pytest tests/unit/detection/test_status.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `T02/E01`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 12 r002 evaluator and dated exhibits`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [x] Both task suites and impacted predecessor checks pass with recorded results.
- [x] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [x] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [x] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
