# Epic 01 implementation record

Branch: `feat/epic01`, based on `main` at `306085d`.

## Story 01.1: canonical identities and manifests

Implemented versioned UTF-8 canonical hashing, revision-set fingerprint normalization, detached manifest validation and shared domain errors. Original ordered arrays and dataset/role/program/revision scope remain part of identity. Invalid numbers, naive timestamps, cycles and unsupported objects are rejected.

Verification: Python 3.12.14, `python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q`.

Result: 61 tests passed; 97.50% branch-aware coverage. The initial red run failed because the three contract modules did not yet exist. Fixtures include exact hash-envelope bytes, altered scopes, reordered revision sets, invalid manifests and incomplete/failed checks.

## Implementation decisions

- Work in the requested feature branch in the clean dedicated checkout. No additional worktree was created; the branch can be moved into one if needed.
- Introduce minimal packaging and test configuration in Story 01.1 so it can be verified before Story 01.2 installs the full locked stack. This changes which commit contains setup, not its final behavior.
- The declared `validate_manifest` interface returns a detached validated JSON dictionary. Durable immutability belongs to artifact storage/publication in later iterations; callers must not treat a mutable dictionary as published immutable evidence.

## Story 01.2: runtime configuration and integration lock

Implemented explicit local/OIDC startup validation, disjoint existing roots, masked database credentials, resource preflight and bounded query/build/cache settings. Added the complete hash-locked environment, Python runtime pin, pinned CI actions, runtime image digest and setup instructions.

Verification: the full pytest/coverage command above passed 103 tests at 97.83% branch-aware coverage. `uv pip check` confirmed all installed packages are compatible. The integration test executes a real Parquet → dbt table model inside Dagster, then reads the closed persisted DuckDB result.

The first full run exposed two fixture problems: a case-sensitive message match and a dbt view retaining a relative Parquet path. Corrected the match and explicitly materialized the fixture as a table; no production validation was weakened.

Live ingestion, application endpoints and deployment remain later iteration work. Review and CI results will be recorded before the PR is presented.
