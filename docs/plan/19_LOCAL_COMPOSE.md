# Epic 19: Local Compose

Spec: `docs/design/LOCAL_COMPOSE.md`.

Global constraints: preserve shared OIDC and loopback-only local authentication; no raw data in Git or images; use real pipelines and workers, immutable migrations and publications; test before implementation.

## Implementation plan

Implement these six deliverables in order. Each gets its own focused failing tests, implementation, green verification and commit. The acceptance criteria above are the binding specification; read [Deployment and Operations](https://github.com/tauliang/fiscal-sentry/blob/main/docs/design/DEPLOYMENT_AND_OPERATIONS.md), [API and Case Service](https://github.com/tauliang/fiscal-sentry/blob/main/docs/design/API_AND_CASE_SERVICE.md) and the [execution contract](https://github.com/tauliang/fiscal-sentry/blob/main/docs/plan/EXECUTION_CONTRACT.md) before changing interfaces.

### Task 1: Repeatable catalog and storage bootstrap

**Files:** add `src/fiscal_sentry/operations/bootstrap.py`, `tests/integration/operations/test_bootstrap.py`; modify `deploy/Dockerfile` to package migrations and initialization assets. Add a numbered migration for the migration ledger if needed; never change an already applied migration.

**Interface:** `bootstrap_local(connection, settings: dict[str, object]) -> dict[str, object]` initializes/validates the local stores and schema and returns a versioned status receipt. Store migration filenames/checksums under a PostgreSQL advisory lock. Run migrations transactionally; reconcile a successful migration on retry instead of replaying its SQL. Recognized existing application schemas require an explicit validated adoption path; refuse unknown schemas.

- [ ] Write failing tests for fresh initialization, second execution, incremental migration, changed checksum, concurrent bootstrap, mid-migration failure and denied storage access.
- [ ] Implement initialization and private secret generation with stable volume ownership and no secret logging.
- [ ] Run the real PostgreSQL tests and affected startup/restore regressions; verify failure leaves no misleading ready receipt. Commit.

**Depends on:** merged Epics 01–18; preserves the Epic 15 shared deployment boundary.

### Task 2: Container-safe local identity and application startup

**Files:** add `src/fiscal_sentry/operations/local.py`, `src/fiscal_sentry/api/demo_auth.py`, `deploy/local-entrypoint.py`, `tests/unit/operations/test_local_startup.py`, `tests/integration/api/test_demo_auth.py`; modify the web sign-in flow and its tests.

**Interfaces:** `load_local_settings(env: dict[str, str]) -> tuple[dict[str, object], bytes]`; `create_local_application() -> FastAPI`; demo session response `{contract_version, request_id, access_token, expires_at}` for one of the two allowlisted personas. Generate/persist a local RSA key pair during 19.1, issue bounded JWTs and reuse the API's verified issuer/audience/signature/expiry path through a trusted local key resolver. Derive roles/scopes on the server. Register the demo session route only in this local factory, not the shared application.

- [ ] Write failing tests for expired/forged tokens, altered roles/scopes, a missing local-mode flag and absence of demo routes from shared startup. Add browser tests for both personas and memory-only tokens.
- [ ] Add the explicit local entry point and sign-in controls without changing shared OIDC validation or the existing loopback local-auth rule.
- [ ] Run affected authentication/startup/UI coverage tests; demonstrate that the shared factory rejects demo configuration. Commit.

**Depends on:** 19.1.

### Task 3: Application-owned fictional demo publication

**Files:** add `src/fiscal_sentry/operations/demo_seed.py`, `config/demo/scenarios.json`, `tests/integration/operations/test_demo_seed.py`; adapt existing publication/reference/linkage modules only where a supported interface is missing.

**Interface:** `seed_local_demo(connection, settings: dict[str, object]) -> dict[str, object]` returns a versioned seed manifest with source/publication IDs and fixture activation. Generate synthetic Parquet in the designated fixture volume; invoke real normalization, qualification, feature, detection and publication interfaces. Register dated reference context, product relationships and the fictional link proposal through their existing contracts. Do not import fixtures from `tests/` or commit generated Parquet.

- [ ] Write failing tests for usable published counts/evidence, idempotent seeding, changed seed-version conflicts, missing/corrupt evidence, restart with existing user cases and disabled seeding against an external raw root.
- [ ] Implement a bounded seed dataset and stable identities; resume interrupted bootstrap safely and keep user-created records intact.
- [ ] Verify original identifiers, program/date boundaries and blocked live capabilities; run affected publication/linkage regressions. Commit.

**Depends on:** 19.1 and 19.2.

### Task 4: Root Compose stack and automatic workers

**Files:** add root `compose.yaml`, `deploy/compose.raw.yaml`, `deploy/Caddyfile.local`, `deploy/Dockerfile.web.local`, `.env.example`; modify runtime entry points/images as required; add `tests/integration/deployment/test_compose.py`.

**Service contract:** database healthy → bootstrap exits successfully → API and query/export worker start → edge becomes available on `127.0.0.1:${FISCAL_PORT:-8080}`. Use the distinct project name `fiscal-sentry-local` and named volumes for the default profile; never reuse the shared deployment's volume names. Reuse existing locked image builds and existing worker implementations. Include private Dagster services only when required by a documented application flow; installing idle orchestration services does not satisfy analytical execution. Keep `deploy/compose.yaml` as the shared profile.

- [ ] Write failing Compose checks for first boot, startup ordering, loopback-only exposure, missing manual secrets, health checks, non-root writes, external read-only mounts and configurable port/resource limits.
- [ ] Implement the local stack; API readiness must depend on the completed schema/seed receipt, not only `SELECT 1`. Start the existing query/export loop with local settings and preserve its lease/session fencing.
- [ ] Build images and run actual clean-volume `up --wait`; submit a query and export and wait for completion without test routes. Verify restart retains them. Commit.

**Depends on:** 19.1–19.3.

### Task 5: Container-based end-to-end and recovery acceptance

**Files:** add `web/playwright.compose.config.ts`, `web/e2e/local-compose.spec.ts`, `tests/integration/deployment/test_lifecycle.py`; update `.github/workflows/ci.yml` with an isolated Compose smoke job and artifact/log cleanup.

**Test contract:** a unique Compose project and disposable volumes per run; browser tests target the built UI and containerized API. Seeded data and the continuously running worker replace the existing fixture server's `__test__` controls. Never reset developer volumes during tests.

- [ ] Write failing tests for the full analyst/reviewer/export/link-review journey, denied scope, persistence after `down/up`, database readiness failure, worker interruption/recovery and a refused migration checksum change.
- [ ] Implement only the harness/diagnostic improvements needed by those tests. Capture service states, redacted logs and startup timings on failure; do not hide a blocked check as skipped success.
- [ ] Run Python/UI coverage, the container browser suite and Linux lifecycle tests. Repeat the clean-start/persistence acceptance on macOS arm64 and record the environment. Commit.

**Depends on:** 19.4.

### Task 6: Runbook and release evidence

**Files:** update `README.md`, `docs/plan/README.md`; add `docs/runbooks/local-compose.md`, `docs/implementation/EPIC19.md` and `docs/plan/19_LOCAL_COMPOSE.md` containing the final task contracts.

- [ ] Follow the documentation from a fresh checkout using only Docker/Compose. Record host versions, cold build time, built-image readiness time, resource use and the exact passing commands/results.
- [ ] Document volume ownership, private secrets, default fictional scope, persona switching, external-source mode, persistence and destructive reset. Keep shared deployment/live qualification limitations explicit.
- [ ] Review the completed implementation against every acceptance item; link commits and validation evidence, then close the epic only when those criteria are accepted. Commit documentation.

**Depends on:** 19.5.

## Review focus

1. A clean checkout must work without hidden files or host runtimes — 19.4/19.5 fresh-volume acceptance.
2. Restart or concurrent bootstrap must not erase data, duplicate events or partially apply migrations — 19.1/19.3/19.5.
3. Container networking must not turn demo authentication into a shared-deployment bypass — 19.2/19.4 denied-auth and port-binding checks.
4. Unavailable data/workers must remain visible failures, with no false completed/clean result — 19.3/19.5.
5. External real sources must stay read-only and separate from generated demo data and writable stores — 19.3/19.4 external-root acceptance.
