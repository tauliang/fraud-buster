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
