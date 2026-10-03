# Epic 15 implementation evidence

Branch `feat/epic15` starts at main `610425a6f3f390def7192d63f737690eefe4404f`. Stories #44 and #45 belong to epic #43. No raw sources, credentials, notes or generated full-data artifacts are committed.

## Story 15.1: deployable services and restore verification

O01/A02 uses a synthetic R001 publication, a real PostgreSQL 14 catalog and a pinned fictional case. Behavioral RED: four missing restore-report/validation assertions failed. GREEN: backup uses an exported repeatable-read snapshot, immutable object closure and table hashes; an empty isolated database is restored with PostgreSQL tools. Case responses match exactly, original triggers recompute, denied scopes remain denied, and evidence still opens with the original artifact directory temporarily unavailable. Unsafe source/nonempty targets and tampered/missing backup objects are refused.

Startup and worker fixtures also passed RED→GREEN: shared mode requires validated OIDC settings and a 32-byte signing secret; liveness survives database unavailability while readiness returns 503; the private worker executes accepted bounded queries and then becomes idle. Trusted restore mounts reject writes and URI escapes.

Final Python suite: **670 tests passed, 92.03% branch-inclusive coverage**. Focused operations suite: nine tests passed. Both pinned Docker images built; Compose configuration validated. Container liveness/readiness smoke uses fictional secrets and no external network. The current Docker context is a remote Colima daemon and cannot mount this host's Documents/raw directory; full live Compose activation is unqualified.

The deployment serves API/web over TLS, with OIDC and private DB/Dagster services, immutable raw mounts, separate writable roots and a bounded query/export worker. Dagster exposes the existing qualified feature graph. Shared automatic analytical submission/publication still requires an operator job/config resolver and qualified completion producer; it is recorded as a deployment gate, not claimed as a completed full pipeline.

## Rulings

# SDD ledger — plan: docs/plan/15_PILOT_QUALIFICATION.md
Todo: Task 1 in progress; Task 2 pending.
Ruling: Reuse the clean dedicated checkout and create feat/epic15 from main610425a after PR68 merged — established authorized branch workflow — cost if wrong: concurrent branch work needs another checkout.
Pre-flight: Task1 produces a real isolated PostgreSQL/artifact restore integrity report and deployable private services; Task2 consumes restored integrity and pinned inputs to report qualification, resource measurements and independent reviewer evidence. Missing live sources/reviewers remain explicitly unqualified, never fabricated acceptance.
Ruling: Use durable local POSIX volumes for the pilot, so no object-storage adapter is added — the plan makes that adapter conditional on shared object hosting — cost if wrong: an object-store deployment needs a separately qualified adapter.
Ruling: Preserve frozen logical artifact roots through trusted read-only restore mounts — rewriting embedded paths would invalidate bundle hashes — cost if wrong: restore operators must configure matching trusted mounts before serving relocated evidence.

## Story 15.2: source qualification and evaluated pilot tooling

Behavioral RED: six qualification/budget/retry/version/failure/review assertions failed before implementation. GREEN includes ten qualification fixtures, three real-build concurrency fixtures, configurable-root precedence and failure checks, and default-public-schema restoration. The final affected operational suite and coverage are recorded below.

Full-source qualification ran against the previously downloaded files through **HHS_DATA_ROOT**, with four threads, 8192 MB DuckDB memory, 20480 MB spill and a 900-second per-query deadline. Hardware: arm64, 14 logical CPUs, 38,654,705,664 RAM bytes. All four whole-file SHA-256/byte/row baselines match; all-column engine-cold and engine-warm scans agree. OS/storage cache was uncontrolled.

| Source | Verified rows | Profile seconds | Duplicate grain extra rows |
|---|---:|---:|---:|
| revoked | 7,547 | 0.02 | 0 |
| enrollment | 65,970,112 | 14.16 | 18,346,455 |
| ndc | 21,515,000 | 4.64 | 0 |
| hcpcs | 238,015,729 | 80.94 | 0 |

The 18,346,455 enrollment repetitions are at the visible source grain; missing publisher keys preclude interpreting them as erroneous enrollment. Spending sources cover 2018-01 through 2024-12. Identifier/check-digit and amount diagnostics are retained as data-quality observations; monetary and cross-program capabilities remain blocked. HCPCS duplicate-grain profiling exceeded 512 MB and 2048 MB limits before succeeding at 8192 MB. Those failures were explicit `source_memory_limit`, with no clean-result claim.

The authenticated HTTP fixture ran five clients, each with two reads and separate PostgreSQL sessions, while a real synthetic immutable publication was built. Measured fixture p95 was 0.0731 seconds over ten requests and build wall time 0.2829 seconds; every read overlapped the build. These values are synthetic functional measurements, not full-source throughput or live acceptance. The operator benchmark script enforces time/RSS/spill ceilings and verifies the closed completion instead of trusting a successful process exit.

Latest full Python regression before the public-schema fix: **686 passed, 91.98% coverage**. Web: **67 passed**, 97.3% statement / 95.08% branch coverage. Final backend and edge images built; Compose validation and Git tracked-source/ignore audits passed. A supplemental real public-schema restore first failed at PostgreSQL’s existing default schema, then passed after omitting only that CREATE SCHEMA archive item; no target schema is dropped.

Qualification report `86a35eab985d3c61727220856aeb31baeab5bdd8bbfd53da42bda2cef82d7800`: source quality verified, overall **blocked** on performance, live restore, live trigger bundles and independent review. No human reviewer results are fabricated. Shared automatic analytical submission/completion wiring and hosting activation remain deployment prerequisites, documented in the runbooks; pilot promotion is not claimed. Generated full-data reports stay in ignored local storage.

User-requested storage configuration: `HHS_DATA_ROOT` drives both local qualification and the Compose read-only raw bind; `--raw-root` overrides it for one run. There is no default raw path inside the repository. Raw trees, columnar/CSV/TSV exports, local settings and generated reports are ignored by Git and Docker. Only metadata, code and documentation are committed.

Final affected operational verification: **26 passed, 89.40% branch-inclusive coverage**; restore 94%, qualification 88%, benchmark 89%, startup 83%, worker 84%. Both story commits pass the user's 80% threshold. Story 15.1 commit: `b075ff4`.
