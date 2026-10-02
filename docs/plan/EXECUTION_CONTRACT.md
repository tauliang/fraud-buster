# Shared implementation execution contract

This document fixes cross-iteration interfaces and test conventions. Read it with the relevant iteration and linked detailed design. All paths and functions below are future implementation contracts.

## Runtime and module conventions

Iteration 01 selects and records a compatible Python runtime/package lock using a tiny integration fixture; later iterations use that environment. Python commands run from the repository root with the package installed in the project environment. Tests use pytest; PostgreSQL integration tests use an isolated disposable database, not a developer's real case database. Frontend commands run from `web` after installation from its lockfile. Use Vitest/Testing Library for component checks and Playwright for cross-service synthetic workflows.

Use standard `Path` from pathlib and `Iterator` from collections.abc. `RecordBatch` is PyArrow's type. A `connection` parameter means the chosen PostgreSQL driver's transaction-capable connection, locked in iteration 01. `FastAPI` and `ReactElement` are framework types. Parameter/return `dict[str, object]` describes a versioned validated JSON contract, not permission to accept arbitrary unvalidated dictionaries. Define schema models in the owning module and serialize them at this boundary.

Create `src/fiscal_sentry/contracts/errors.py` in iteration 01: `IdempotencyConflict`, `StaleVersion`, `Forbidden`, `IntegrityFailure` and `CapabilityBlocked`. They inherit the domain base `FiscalSentryError`, carry stable safe codes, and map to the API status specified in the API design. Expected bad external inputs use domain errors or named unavailable outcomes; programmer defects are not converted to “no signals.” Unit tests may use ValueError for pure contract validation functions as explicitly shown in the plans.

## Shared record shapes

| Contract | Required shape |
|---|---|
| Resolved run context | `run_id`, `attempt`, `fingerprint`, `revision_ids`, `reference_ids`, `transform_commit`, `policy_hashes`, `config_hashes`, `dependency_lock_hash`, `runtime_version`, `build_root`, `resource_limits`, `owner_token` |
| Asset manifest | `contract_version`, `asset_name`, `asset_version`, `run_id`, `inputs`, `outputs`, `checks`, `state`; each output has URI/hash/bytes/rows/schema/partition bounds |
| Revision registration | `revision_id`, dataset ID, artifact SHA-256, observed/expected bytes, source dates, integrity state, schema/mapping versions and recoverable artifact URI |
| Quality ledger | input/retained/structurally rejected row counts, selected count, disjoint `primary_exclusions`, additional overlapping flags, source-row-set references, duplicate-grain interpretation |
| Capability | `status` available/exploratory/blocked, capability/cohort/input versions, reasons, coverage and approval/policy basis |
| Evaluation | outcome, rule/config/input identities, evaluation unit/scope, eligible/nontriggered/triggered/not-evaluable counts, candidates and reasons; unenumerable blocked scope is not assigned invented counts |
| Candidate | signal/family identity inputs, subject role/NPI, program, cohort/code/window, trigger/exact baseline, eligibility/coverage, priority factors and contributing row-set references |
| Case command | command ID, type, expected version, reason, evidence references and typed parameters; actor comes from authentication |
| Durable job | job/request ID, pinned inputs, status/stage, attempt identity, bounded output or safe failure, authorization scope |

A helper called from one task but defined in another must be imported from its owning module. Helpers such as `load_feature`, `collect`, `count_signals`, mocked service results and source file factories in test examples are local fixture utilities, not hidden product APIs. Define them in the named test module or `tests/conftest.py`. Tests import the declared product interface; they may not replace that interface with a stub that returns the asserted value.

## Test fixture construction

Use synthetic NPIs and obvious fictional metadata; do not attach fraud assertions to real providers. Independently verify NPI checksum fixtures and expected categories before using them. Construct tiny Parquet files with exact schemas, explicit row groups, original duplicate payloads and preserved column types. Fixtures for source mappings match the reviewed adapter schema; logical field examples are mapped explicitly rather than used as guessed publisher columns.

Create UTC timestamps and known month intervals; include open-end/sentinel dates, unknown reference history and contrasting program scope. Growth fixtures contain nine exact observed months with baseline `[20,22,24,26,28,30]`, scoring `[100,120,150]` or `[101,120,150]`, one missing-month variant, positive half-median and zero-baseline variants. Monetary fixtures use a synthetic approved interpretation and never imply unresolved live HHS amounts are qualified.

For each task add the assigned invalid/missing, repeat/version, failure and scope fixtures in addition to the printed assertion fragment. A repeat of a pure deterministic transformation must preserve output identity; repeats of commands must deduplicate; changed bodies with reused idempotency keys must conflict. Partial artifact writes or failed queries must not be counted as successful clean scans.

## Review Focus test ownership

The five Review Focus lines in each plan are a task-level test checklist. Use these exact suffixes in the named task's test module so review can locate coverage:

- Task 1: `test_invalid_or_missing_input` and `test_scope_and_provenance`.
- Task 2: `test_repeated_execution`, `test_changed_input_version`, and `test_partial_failure_is_visible`.

Expected behavior is the owning task's documented domain outcome: invalid contract rejection, blocked/not-evaluable input, immutable identity, conflict, preserved prior version or explicit failure. When a pure component has no authorization boundary, scope tests assert dataset/provider-role/program/revision preservation; HTTP/job/case components also test denied access. This is five targeted failure classes per iteration, not permission to test only generic success status.

## Migration, publication and version rules

Apply migrations forward in a disposable database before tests. Enforce unique IDs/foreign keys and transaction behavior in database tests, not only mocked repositories. Use only one writer per private analytical build; published readers are read-only. Artifacts become complete before ready catalog references. A channel activation is generation-checked; a backfill may be ready without being active. Never use mutable “latest” URLs inside a resolved run.

Source IDs, transform/config/policy versions, object hashes and case approval basis cannot be silently reused after semantic changes. Breaking contract changes update detailed design, tests and manifests together. No scope change overrides the source suppression, public-grain, program-history or monetary limitations.

## Verification and commits

Run focused tests before implementation to establish the missing behavior, then after implementation to establish passing behavior. Broaden to impacted predecessor contracts; full suite/qualification checks run at milestone exit. Every gate records actual command, environment and result. Documentation-only planning checks are not software acceptance results.

Each task uses an implementation branch/worktree when execution begins and commits only its reviewed files. Iteration records link commit and verification evidence. Do not push raw data, generated full-source output, private case notes, local secrets or unqualified model artifacts. Deployment/benchmark settings and source manifests may be versioned without embedding those payloads.

## Conditional work

Iterations 16–18 have independent external prerequisites. If prerequisites are absent, implement the explicit blocked path with synthetic fixtures and mark live activation deferred. This does not prevent release of the iteration-15 count-based pilot. Resolve any new peer/rate threshold or probabilistic linkage policy through a reviewed design/config version before implementation; the engineer must not invent a business threshold while coding.
