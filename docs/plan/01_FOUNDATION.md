# Iteration 01: Project foundation and contract types Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A reproducible development environment and validated contract types.

**Architecture:** Extend the existing modular batch/application design through the interfaces below. Preserve immutable analytical inputs and transactional operational state; this iteration does not replace existing case evidence.

**Tech Stack:** Python, PostgreSQL, DuckDB/Parquet, Dagster/dbt, FastAPI and React where named; optional libraries only in their assigned gated tasks.

**Spec:** [Data Model](../design/DATA_MODEL.md), [Deployment And Operations](../design/DEPLOYMENT_AND_OPERATIONS.md). Also read the [shared execution contract](EXECUTION_CONTRACT.md).

**Depends on:** None; the repository currently contains documentation only.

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

### Task 1: Canonical identities and manifests

**Files:**
- Create: `src/fraud_buster/contracts/identity.py`.
- Test: `tests/unit/contracts/test_identity.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: kind and canonical JSON inputs.
- Produces: `canonical_id(kind: str, payload: dict[str, object]) -> str` — stable SHA-256 ID.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_canonical_identity` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
assert canonical_id('config', {'b': 2, 'a': 1}) == canonical_id('config', {'a': 1, 'b': 2})
assert canonical_id('config', {'a': 1}) != canonical_id('revision', {'a': 1})
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/contracts/test_identity.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Reject NaN/Infinity and unsupported objects; preserve ordered arrays; test that reordered set-valued revisions are sorted by the calling fingerprint builder. Define immutable manifest validation in src/fraud_buster/contracts/manifests.py: validate_manifest(payload: dict[str, object]) -> dict[str, object], requiring contract_version, input identities, hashes and completion state.

- [x] **Step 4: Run `python -m pytest tests/unit/contracts/test_identity.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `D01 identity basis`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 01 canonical identities and manifests`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

### Task 2: Runtime configuration and integration lock

**Files:**
- Create: `src/fraud_buster/runtime/config.py`.
- Test: `tests/unit/runtime/test_config.py`.
- Additional files explicitly named in Step 3 belong to this task; shared modules are modified rather than recreated if an earlier iteration already introduced them.

**Interfaces:**
- Consumes: explicit environment settings.
- Produces: `validate_settings(values: dict[str, str]) -> dict[str, object]` — validated resource/auth/root settings.
- Result fields and exception mappings are fixed by the linked design and [shared contract](EXECUTION_CONTRACT.md); fixtures are defined locally in the named test module.

- [x] **Step 1: Write `test_shared_mode_rejects_development_identity` and its named fixture assertions.** Use the concrete assertions below, plus this task's assigned Review Focus fixtures. Define every helper/fixture shown in the test file or conftest; a missing helper is not an acceptable passing test.

```python
with pytest.raises(ValueError):
    validate_settings({'FRAUD_BUSTER_AUTH_MODE': 'local', 'FRAUD_BUSTER_BIND': '0.0.0.0'})
```

- [x] **Step 2: Run the focused tests and confirm they fail because the intended behavior is absent.** Run `python -m pytest tests/unit/runtime/test_config.py -v`. A dependency/import failure is acceptable only for the initial scaffold; after setup, require the behavioral assertion to fail before implementing the behavior.

- [x] **Step 3: Implement the declared interface and module boundary.** Create pyproject.toml, dependency lock, package initialization, tests/conftest.py and .github/workflows/ci.yml in this task. Resolve a compatible Python runtime, Dagster, dbt Core Python v1, dbt-duckdb, DuckDB, PyArrow, FastAPI and PostgreSQL client set; prove one tiny Parquet/dbt integration before locking. Choose and document the exact runtime version, do not use an unpinned latest image. Test missing roots, negative limits, unsafe binding and unknown settings.

- [x] **Step 4: Run `python -m pytest tests/unit/runtime/test_config.py -v` and the affected predecessor regression tests.** Expected: all named assertions pass. Record acceptance trace `O02 configuration basis`; include fixture input/version and actual outcome, not only a test count.

- [x] **Step 5: Review the task diff and commit its files.** Stage only the named task files and required configuration/migrations; use commit message `feat: iteration 01 runtime configuration and integration lock`. Never commit raw sources, private notes, credentials or generated full-data artifacts.

## Iteration exit gate

- [x] Both task suites and impacted predecessor checks pass with recorded results.
- [x] Demonstrate the iteration's stated goal using synthetic or explicitly qualified inputs; unavailable live prerequisites are recorded as blocked.
- [x] Update the [iteration ledger](README.md) with commit, verification evidence and unresolved external blockers.
- [x] Keep any changes to contract interpretation explicit in the detailed design and its fixtures. Do not proceed to a dependent iteration on a failed interface contract.

Acceptance evidence and implementation decisions: [Epic 01 implementation record](../implementation/EPIC01.md).
