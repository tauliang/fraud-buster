# Epic 19: one-command local Docker deployment

Implemented on `feat/docker` for [issue #73](https://github.com/tauliang/fraud-buster/issues/73). Specification: [local Compose](../design/LOCAL_COMPOSE.md); [six-task plan](../plan/19_LOCAL_COMPOSE.md); [operator runbook](../runbooks/local-compose.md).

**December 10 acceptance update:** the formerly blocked native Linux x86_64 gate has now executed successfully at `948d9d3` in [CI run 48583593224](https://github.com/tauliang/fraud-buster/actions/runs/48583593224). All five actual container lifecycle checks and both compiled-browser workflows passed; the separate backend/UI/build/API-browser job also passed. A fresh macOS arm64 Colima run passed the same container/browser checks. [Current operational evidence](1210_OPERATIONS.md) records exact versions, timings, artifacts and cleanup. The historical billing and Linux-pending statements below describe the original verification attempt and are superseded by this dated result. Real-source pilot and independent-review gates remain separate.

## Delivered behavior

`docker compose up --build -d` starts a compiled React app at `http://localhost:8080`, backed by PostgreSQL, FastAPI and automatic query/export processing. No hidden environment file, manually created secrets, host Python/Node runtime, downloaded HHS data, certificate or external identity provider is needed.

A short storage initializer prepares private named volumes and persistent credentials. Non-root bootstrap applies checksum-pinned migrations transactionally and publishes application-owned fictional data using actual normalization, qualification, feature, detection, evidence and publication contracts. It includes an R001 lead, a second count publication, dated status context, product relationships with unknown counterparties, and a manual identity proposal with a missing original NPI.

The analyst/reviewer workflow creates pinned cases, saves observations/interpretations/evidence requests, performs independent readiness review, invalidates approval on material edits and downloads verified historical exports. Queries and exports use the existing durable worker and lease/session fence. Locally generated RSA tokens reuse the existing verified JWT path; roles/scopes are fixed server-side. Shared OIDC deployment and loopback-only local authentication remain intact.

## Commit ledger

| Task | Commit | Deliverable |
|---|---|---|
| 19.1 | `0cce4a0` | Transactional migration bootstrap and persistent secret generation |
| 19.2 | `6a82844` | Explicit local factory, fixed personas and memory-only sign-in |
| 19.3 | `db25e54` | Real fictional publication, references, graph and link proposal |
| 19.4 | `b134900` | Private Compose stack, named volumes and automatic workers |
| 19.5 | `8b26273` | Actual container/browser lifecycle, recovery, denied identity tests and Linux CI |
| 19.6 | See branch history | README, runbook, iteration ledger and this evidence |

## Local verification, October 3, 2026

Commands ran against the implementation; skips are listed separately.

| Verification | Result |
|---|---|
| `python -m pytest --cov=fraud_buster --cov-branch --cov-report=term-missing -q` | 861 passed, 5 opt-in Docker tests skipped, 3 existing dependency warnings; 92.07% branch-inclusive coverage |
| `npm --prefix web run coverage` | 83 tests passed; 96.80% statements, 93.48% branches; all per-module 80% gates passed |
| `npm --prefix web run build` | Passed; existing large-chunk advisory remains |
| `npm --prefix web run e2e` | Existing eight PostgreSQL/API browser tests passed |
| Colima, `FRAUD_BUSTER_COMPOSE_ACCEPTANCE=1 python -m pytest tests/integration/deployment/test_lifecycle.py -q` | All five actual lifecycle tests passed in 94.31 s, including both compiled-browser tests |
| Docker Desktop, same command with `DOCKER_CONTEXT=desktop-linux FRAUD_BUSTER_ACCEPTANCE_PORT=18074` | All five actual lifecycle tests passed in 95.85 s, including both compiled-browser tests |

Changed/new Python modules exceed the requested 80% branch-inclusive coverage: bootstrap 96.12%, local startup 98.97%, demo seed 98.73%, demo auth 97.30%, shared startup 86.54%, worker 85.71%, query worker 92.47%.

The five opt-in tests build unique projects and disposable volumes. They exercise fresh/repeat startup; automatic contributing-row queries and verified exports; `down/up` persistence; queued-job recovery and a real process crash; database outage; refused migration checksum changes; unauthorized identities/actions and owner scopes; and the full compiled UI journey. No application service runs pytest, Vite or fixture-server controls. Browser traces are disabled to keep bearer tokens out of trace artifacts; lifecycle diagnostics redact secrets/tokens.

### Measured environments and startup

| Environment | Engine / Compose | Allocation | Fresh startup with cached builds |
|---|---|---|---|
| macOS arm64, Docker Desktop | Docker 28.4.0; Compose 2.39.2-desktop.1 | 14 CPUs, 8,217,473,024 bytes RAM | 17.09 s, including cached build/export |
| macOS arm64, Colima Linux guest | Docker 29.5.2; Compose 2.39.2-desktop.1 | 4 CPUs, 8,307,101,696 bytes RAM | 17.42 s, including cached build/export |

A separate tracked-files-only checkout was created from commit `8b26273` with `git archive`; it contained no local `.env`, secrets, virtual environment, browser dependencies or downloaded datasets. Only Docker commands built and started its runtime. `docker compose build --no-cache` took **30.52 s** with pinned base images already cached; this measures uncached application layers, not an entirely empty Docker engine. `docker compose up --wait --wait-timeout 300` then took **16.95 s** on fresh default-project volumes and published only `127.0.0.1:8080`. The reference allocation is 8 GiB Docker RAM and 20 GiB available disk for images/cache; cold base-image downloads vary with the network. Existing engine caches/projects were not deleted to simulate an empty machine.

### External source check

A separate Docker Desktop project mounted the existing four HHS Parquet sources through `deploy/compose.raw.yaml`. The API could read each four-byte Parquet header, could not write the raw directory, and reached readiness with `seeded=false`, `starting_points=null` and an `unseeded` receipt. PostgreSQL contained **zero analytical snapshots**. No source qualification/publication or multi-gigabyte download ran. The disposable project's volumes were removed afterward; source files were unchanged. The remote Colima host cannot be assumed to share macOS source paths; mount accessibility is a separate check.

## Acceptance audit and remaining gate

| Requirement | Evidence / status |
|---|---|
| One-command clean startup, same-origin UI/API, private configurable port | Clean tracked checkout and actual lifecycle runs; rendered config tests verify only the loopback edge port |
| Private stable credentials, immutable migrations, repeat/concurrent/incremental startup | PostgreSQL bootstrap tests cover replay, checksum changes, removal, concurrency, partial SQL failures and untracked tables/views/domains/functions; private-store tests cover permissions and partial credentials |
| Fixed scoped personas, forged/expired tokens rejected, shared boundary preserved | Real cryptographic/API tests, trusted Host tests, existing shared-startup tests, browser persona switching and empty browser storage |
| Useful qualified fictional publications and pinned evidence | Real pipeline seed tests, interrupted-seed rollback/resume, usable R001/evidence, second count publication and container browser journey |
| Case review, distinct reviewer, material invalidation and verified old export | Browser tests inspect evidence, execute queries, save structured notes, switch reviewer, approve, change selected release, invalidate approval and verify earlier export bytes/hash and pinned state |
| Context/graph/link uncertainty and live capability gates | Real graph/reference/link contracts, browser tests and existing monetary/model/linkage regression suites |
| Persistent volumes and recovery | Actual `down/up` preserves cases/query results/export bytes; real worker crash and database/migration failures exercised |
| Optional read-only external data with no automatic publication | Actual Docker Desktop source-header/read-only/unseeded check above; `.dockerignore` excludes raw/columnar files and private runtime state |
| Coverage and README/runbook/iteration ledger | Results above; linked documentation |
| Native Linux x86_64 Compose/browser acceptance in CI | **Blocked, not passed:** the new Ubuntu CI job was not started because of GitHub billing/spending limits |

[CI run 37162579279](https://github.com/tauliang/fraud-buster/actions/runs/37162579279), for `8b26273`, reports both jobs failed before starting with the annotation: “The job was not started because recent account payments have failed or your spending limit needs to be increased.” There are no executed steps to count as verification. The Linux `local-compose` job is implemented and must be rerun after the account restriction is resolved. Native Linux x86_64 is not represented by the arm64 Docker Desktop/Colima results. Issue #73 remains open until that acceptance gate is resolved.

## Execution decisions

1. Reuse the clean dedicated checkout on the explicitly requested `feat/docker` branch. Existing session preference uses it and no user changes were present. **Cost if wrong:** another checkout would be needed.
2. Add a permission/secret initializer before PostgreSQL, then run schema/seed bootstrap as UID 10001. The database password must exist before PostgreSQL starts. **Cost if wrong:** startup ordering or volume ownership must be revised.
3. Build the runtime image once in init-storage and use project-scoped tags for consumers. Docker Desktop rejected competing image exporters. **Cost if wrong:** a different Compose build policy would be needed.
4. Refuse every untracked schema; use a fresh local store or verified tracked restore. Earlier shared catalogs have no trustworthy migration checksum ledger. **Cost if wrong:** migrating one needs separately reviewed adoption tooling.

The approved plan does not require idle Dagster services for the local case workflow; real pipeline publication occurs in bootstrap, and existing background workers execute accepted query/export jobs. Shared orchestration remains available in its existing profile. Full-source performance qualification, confirmed-fraud conclusions, shared hosting, external referrals and live conditional capabilities are not claimed here.

## Final review and focused fixes

A fresh read-only reviewer found no Critical findings, two Important findings and no Minor findings. Both Important findings were fixed in one pass: seed feature execution and registered query execution now honor configured analytical budgets; external raw-directory access is checked at application startup and each readiness check. Four regression tests reproduced the prior failures, including permission restoration without seeding or modifying sources. Query time, row and output ceilings remain bounded. Feature contracts express memory/spill in whole decimal MB, so byte ceilings are rounded down.

The reviewer declined to judge four matters; these are the explicit rulings:

5. Keep full-source performance and live-data qualification outside this local evaluation epic — no automatic qualification or full-source performance claim is made — cost if wrong: source qualification and performance work must precede live evaluation.
6. Keep shared-hosting operational acceptance outside this local evaluation epic — its authentication boundary was reviewed, but shared deployment was not exercised — cost if wrong: shared deployment needs separate operational acceptance.
7. Leave native Linux x86_64 compatibility unverified and issue #73 open until its CI gate runs — GitHub billing prevented execution — cost if wrong: a Linux-specific failure could require follow-up fixes before acceptance.
8. Keep live monetary/model/probabilistic-link activation gated — the local fixtures do not authorize these capabilities on live data — cost if wrong: capability activation needs separate validation and implementation.

Post-review verification: 61 focused tests passed; the full Python suite passed 861 tests with 92.07% coverage; all 83 UI tests and coverage gates passed; Docker Desktop passed all five lifecycle tests in 95.85 s and Colima in 94.31 s, each including both browser workflows. A disposable read-only Docker bind was additionally tested as UID 10001: permission removal was rejected, restoration recovered access and source bytes were unchanged. No minor findings were deferred.
