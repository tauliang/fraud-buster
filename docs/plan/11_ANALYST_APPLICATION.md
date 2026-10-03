# Iteration 11: Analyst workspace and first complete workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** An analyst can inspect a lead, review a case and export evidence.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Analyst Experience](../design/ANALYST_EXPERIENCE.md), [Api And Case Service](../design/API_AND_CASE_SERVICE.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** Iteration 10.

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

### Task 1: Snapshot-aware health and lead screens

**Files:**
- Create: `web/src/features/leads/LeadQueue.tsx`.
- Test: `web/src/features/leads/LeadQueue.test.tsx`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: authorized versioned API responses.
- Produces: `LeadQueue({snapshotId}: {snapshotId: string}) -> ReactElement` — health,lead,signal/provider views with coverage context.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_blocked_and_missing_are_not_empty_results` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```typescript
expect(screen.getByText('Analysis blocked')).toBeVisible();
expect(screen.queryByText('No signals found')).not.toBeInTheDocument();
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `cd web && npm test -- --run src/features/leads/LeadQueue.test.tsx`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create web/package.json, lockfile, src/api/client.ts, src/features/health and src/features/providers. Use Vitest/Testing Library with deterministic fixtures. Show snapshot/date/role, exact growth values, missing-month gaps, source diagnostic labels and truncated-preview limits. Cursor/filter changes reset pagination; render accessible table alternatives and errors instead of empty queues.

- [x] **Step 4: Run `cd web && npm test -- --run src/features/leads/LeadQueue.test.tsx` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `Q01/R02/A02 UI`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 11 snapshot-aware health and lead screens`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Case workspace and end-to-end path

**Files:**
- Create: `web/src/features/cases/CaseWorkspace.tsx`.
- Test: `web/e2e/review.spec.ts`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: pinned case version, commands and exports.
- Produces: `CaseWorkspace({caseId}: {caseId: string}) -> ReactElement` — draft-preserving review workflow and audit history.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [ ] **Step 1: Write `test_review_conflict_and_old_evidence` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```typescript
await expect(page.getByText('Case changed; review the latest version')).toBeVisible();
await expect(page.getByLabel('Review note')).toHaveValue('unsaved explanation');
```

- [ ] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `cd web && npx playwright test e2e/review.spec.ts`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [ ] **Step 3: Implement the declared interface and module boundary.** Use Playwright synthetic API/database fixtures. Complete source → signal → attached case → disposition → pinned export. Simulate competing analyst update, preserve draft, require explicit reapply; simulate new snapshot while old case stays pinned. Test second-review UI, invalidated approval, keyboard focus, loading/failure and safe download. No unrestricted browser persistence of notes.

- [ ] **Step 4: Run `cd web && npx playwright test e2e/review.spec.ts` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `C01/C03/C04 UI`; include fixture input/version and actual outcome, not only a test count.

- [ ] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 11 case workspace and end-to-end path`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [ ] Both task suites and impacted predecessor checks pass with recorded results.
- [ ] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [ ] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [ ] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.
