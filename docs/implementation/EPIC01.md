# Epic 01 implementation record

Branch: `feat/epic01`, based on `main` at `306085d`.

## Story 01.1: canonical identities and manifests

Implemented versioned UTF-8 canonical hashing, revision-set fingerprint normalization, detached manifest validation and shared domain errors. Original ordered arrays and dataset/role/program/revision scope remain part of identity. Invalid numbers, naive timestamps, cycles and unsupported objects are rejected.

Story commit: `74a6914` (pushed). D01 identity basis: contract version 1 hashes the independently specified `config` envelope with payload `{a: 1, b: 2}` identically after key reordering. The synthetic `hcpcs`/billing/Medicaid/revision-one fixture changes identity when any scope field changes. The version-1, two-row manifest remains detached after its caller-owned output is mutated.

Verification: Python 3.12.14, `python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q`.

Result: 61 tests passed; 97.50% branch-aware coverage. The initial red run failed because the three contract modules did not yet exist. Fixtures include exact hash-envelope bytes, altered scopes, reordered revision sets, invalid manifests and incomplete/failed checks.

## Implementation decisions

- Work in the requested feature branch in the clean dedicated checkout. No additional worktree was created; the branch can be moved into one if needed.
- Introduce minimal packaging and test configuration in Story 01.1 so it can be verified before Story 01.2 installs the full locked stack. This changes which commit contains setup, not its final behavior.
- The declared `validate_manifest` interface returns a detached validated JSON dictionary. Durable immutability belongs to artifact storage/publication in later iterations; callers must not treat a mutable dictionary as published immutable evidence.

## Story 01.2: runtime configuration and integration lock

Implemented explicit local/OIDC startup validation, disjoint existing roots, masked database credentials, resource preflight and bounded query/build/cache settings. Added the complete hash-locked environment, Python runtime pin, pinned CI actions, runtime image digest and setup instructions.

Story commit: `2ad563a` (pushed). O02 configuration basis: Python 3.12.14 with explicit temporary raw/build/published directories and 64 MiB memory/spill budgets produces typed settings. Local binding to `0.0.0.0` is rejected; repeated validation preserves settings, a thread-count change is visible, and failed disk preflight raises a visible validation error. The two-row Parquet fixture `[12, 18]` produces exactly one persisted dbt/DuckDB row `("fixture", 30)` under Dagster.

Verification: the full pytest/coverage command above passed 103 tests at 97.83% branch-aware coverage. `uv pip check` confirmed all installed packages are compatible. The integration test executes a real Parquet → dbt table model inside Dagster, then reads the closed persisted DuckDB result.

The first full run exposed two fixture problems: a case-sensitive message match and a dbt view retaining a relative Parquet path. Corrected the match and explicitly materialized the fixture as a table; no production validation was weakened.

Independent review found malformed manifest outcomes escaping as TypeError and malformed OIDC ports/whitespace being accepted. Regression tests reproduced both failures before the fixes. Final local verification: **119 tests passed, 98.48% branch-aware coverage**; manifest and runtime modules each reached 100%. No review findings were deferred.

GitHub's Ubuntu CI passed for Story 01.2 at [run 37080483207](https://github.com/tauliang/fiscal-sentry/actions/runs/37080483207); the same coverage gate runs on every feature push and PR. Live ingestion, application endpoints, container deployment and PostgreSQL connectivity remain later iteration work. This iteration validates configuration and the synthetic analytical stack, not live operation.
