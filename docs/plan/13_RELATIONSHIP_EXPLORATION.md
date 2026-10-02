# Iteration 13: Qualified product relationships and bounded graphs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Known provider-role relationships with explicit missing coverage.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Detection Engine](../design/DETECTION_ENGINE.md), [Analyst Experience](../design/ANALYST_EXPERIENCE.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 12.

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

### Task 1: Qualified NDC edge aggregation

**Files:**
- Create: `src/fiscal_sentry/features/relationships.py`.
- Test: `tests/integration/features/test_relationships.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: validated product cohort and both usable roles.
- Produces: `build_edges(input_manifest: dict[str, object], context: dict[str, object]) -> dict[str, object]` — monthly edges, known-subset denominator and coverage manifests.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_unknown_counterparties_are_in_coverage_not_edges` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
result = build_edges(missing_role_input, run_context)
assert result['edge_lines'] == 12
assert result['unknown_counterparty_lines'] == 24
assert result['concentration_scope'] == 'known_subset'
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/features/test_relationships.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Product validation requires dated source/reference semantics; preserve raw NDC and block unknown mapping cohorts. Fixture includes 12 known and 24 unknown-counterparty lines with otherwise qualified product. Test placeholders, invalid IDs, zero denominator and no sum of beneficiary counts. Initial output is exploration, not R003 allegation thresholds.

- [ ] **Step 4: Run `python -m pytest tests/integration/features/test_relationships.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `R04`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 13 qualified ndc edge aggregation`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Bounded neighborhood API and viewer

**Files:**
- Create: `src/fiscal_sentry/queries/neighborhood.py`.
- Test: `tests/integration/queries/test_neighborhood.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: SQL edge mart and authorized role-aware subject.
- Produces: `select_neighborhood(snapshot_id: str, subject: dict[str, object], limits: dict[str, int]) -> dict[str, object]` — bounded nodes/edges with hidden counts and coverage.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_graph_limits_and_role_labels` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
graph = select_neighborhood(snapshot_id, subject, {'nodes': 100, 'edges': 500})
assert len(graph['nodes']) <= 100
assert len(graph['edges']) <= 500
assert graph['truncated'] is True
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/integration/queries/test_neighborhood.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Use SQL filtering first; NetworkX only for selected graphs. Create web/src/features/providers/RelationshipGraph.tsx with Cytoscape.js and table equivalent. Edge labels state observed role co-occurrence. Test authorization, disconnected graph, deterministic truncation and explicit expansion respecting limits.

- [ ] **Step 4: Run `python -m pytest tests/integration/queries/test_neighborhood.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `R04/O02`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 13 bounded neighborhood api and viewer`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
