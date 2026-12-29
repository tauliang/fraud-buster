# Deployment and operations

## Process topology

The pilot uses a React web frontend, FastAPI application, PostgreSQL, Dagster web/daemon and user-code workers, plus an outbox dispatcher/reconciler. A query worker executes bounded analytical templates. These are process responsibilities; a small deployment can colocate dispatcher/reconciler jobs without creating a new distributed platform.

```mermaid
flowchart LR
    B[Analyst browser] --> EDGE[TLS and authentication boundary]
    EDGE --> UI[React static application]
    EDGE --> API[FastAPI]
    API --> PG[(PostgreSQL)]
    PG --> DISP[Outbox dispatcher]
    DISP --> DAG[Private Dagster services]
    DAG --> BUILD[Private build worker]
    API --> Q[Bounded query worker]
    RAW[Read only raw artifacts] --> BUILD
    BUILD --> STORE[Immutable snapshot and evidence storage]
    STORE --> Q
    BUILD --> PG
```

Raw mounts are read-only. Build scratch and immutable publication roots are separate. PostgreSQL and Dagster administration are private to operators. Do not expose a DuckDB file to concurrent writers. Initial deployment uses a single analytics build; published read-only snapshots can be queried while a new build runs.

## Configuration contract

| Configuration | Meaning and initial policy |
|---|---|
| `HHS_DATA_ROOT` | Existing verified source workspace; no machine-specific default |
| `FRAUD_BUSTER_BUILD_ROOT` | Private scratch with enough space for outputs/spill |
| `FRAUD_BUSTER_ARTIFACT_ROOT` | Durable immutable artifacts or supported object URI |
| `DATABASE_URL` | Secret-supplied PostgreSQL connection; never logged |
| `FRAUD_BUSTER_AUTH_MODE` | Explicit local loopback development or validated OIDC shared mode |
| OIDC issuer/audience/JWKS settings | Validate configured issuer, audience and token expiry; bounded key cache |
| `FRAUD_BUSTER_ANALYTICS_THREADS` | Initial four scan threads per build |
| `FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT` | Explicit build budget below available host memory |
| `FRAUD_BUSTER_SPILL_LIMIT` | Explicit scratch capacity ceiling with preflight free-space check |
| `FRAUD_BUSTER_BUILD_CONCURRENCY` | One for pilot |
| Query timeout/output limits | Per registered template, never client-overridable above operator bounds |
| Catalog poll enable/cadence | Disabled until operator enables release discovery |

Validate configuration on startup and fail on missing roots, unsupported auth modes, unsafe shared binding or invalid resource ceilings. Use secret management appropriate to hosting; supply example names without secrets in repository documentation. Pin compatible dependencies and container digests after integration qualification.

A proposed development machine has eight cores, 16–32 GB RAM and at least 50 GB free working space. These are starting assumptions, not tested capacity guarantees. Allocate independent process headroom rather than allowing the build to consume all host memory. Preflight estimated output/spill requirements before launching full transforms.

## Serving strategy

Publish compact queue indexes and case state in PostgreSQL. Provider summaries use bounded precomputed marts or local immutable snapshots. Shared workers cache artifacts by content hash with size checks; cache eviction cannot remove authoritative storage. A query pins one snapshot for its lifetime. Object-store latency or downloads are included in cold-cache benchmarks.

Static frontend assets and API versions deploy together with a compatibility window for in-flight clients. Operational migrations run before switching traffic. Rollback uses a compatible prior application image and snapshot pointer; do not reverse destructive migrations as an automatic rollback.

## Health and observability

Liveness indicates process health. Readiness checks required database connectivity, configured authentication and catalog access, not a full corpus scan. Worker health reports queue lease ownership, artifact-root availability and resource budget. Dagster failure does not corrupt existing read-only analysis but prevents new runs and should surface as degraded execution.

Structured logs contain request/run/snapshot IDs, asset/stage, error code, durations and safe context. Avoid tokens, unrestricted notes and full source payload dumps. Metrics include transfer/integrity failures, rows and disjoint exclusions, capability blocks, join expansion, output counts, publication latency, queue age, retries, memory/spill, query latency and case conflicts.

Alert on failed integrity/contract checks, publication failure, stale leased work, low scratch capacity and backup failure. Blocked monetary analysis is a visible policy status rather than a repeatedly paging infrastructure incident. Alert thresholds are configured after a baseline measurement; suppress duplicate alerts for one persistent incident.

## Backups and retention

Before shared use, define and test provisional objectives: PostgreSQL recovery point <=24 hours and service recovery <=one business day. These are proposed pilot objectives. Daily backups include database metadata/cases/events, a referenced-artifact inventory and immutable manifest hashes. Use continuous/PITR backups if a shorter recovery point is required. Immutable evidence must be durably stored before catalog commit.

Restore into an isolated environment, validate manifests/hashes, reopen sampled cases against their original snapshots, check event sequence and authorization, then activate service. Record elapsed time and actual recovered point. An exported hash ledger provides tamper evidence; it does not make a privileged administrator incapable of altering storage.

Artifact deletion requires an explicit policy and reference/hold inventory. Staging cleanup is separate from evidence retention. Defaults never delete case-referenced evidence because an analysis snapshot is no longer active.

## Failure runbooks

| Incident | Operator response | Resume condition |
|---|---|---|
| Hash mismatch | Quarantine transfer, compare pinned metadata, retry verified source | Whole-artifact integrity succeeds |
| Schema drift | Stop adapter, capture diff, revise mapping and fixture | Reviewed new contract/version |
| Extreme amount diagnostics | Preserve values, record issue and blocked cohort | Documented source/policy qualification; not arbitrary trimming |
| Build crash/spill exhaustion | Preserve stage/error, stop owner, reclaim bounded scratch | New attempt with resource preflight |
| Publication interrupted | Reconcile completion manifest and DB state | Validated idempotent transaction; prior pointer remains valid |
| Database unavailable | Stop writes and submissions; retain durable artifacts | DB recovered and request/outbox reconciliation complete |
| Missing evidence object | Disable affected download/result and record integrity incident | Restore exact hash-matching artifact; never fabricate replacement |
| Duplicate dispatch | Attach to deterministic run; inspect lease/ack state | One effective build/publication |
| Authorization failure | Deny operation, log safe audit event | Valid identity and scope verified |

## Scaling triggers

Measure full transforms and serving first. If the batch window is repeatedly exceeded after query/partition optimization, evaluate parallel/distributed execution. If serving needs exceed bounded snapshot lookups, evaluate a dedicated analytical service. If concurrent writers require shared mutable analytical tables, evaluate a cataloged table format. Preserve revision/evidence interfaces through those changes. Streaming, Kubernetes and a graph database are not pilot prerequisites.

## Iteration 14 staging retention

Register staging inventory with its pipeline run, exact URI/content hash/bytes and catalog creation time. Collection is limited to direct children of an explicit canonical staging root, after a configurable seven-day grace period and a failed/cancelled owner. Unknown objects, active runs, changed files, symlinks, out-of-root locations, administrative holds and catalog references are retained. All completed catalog objects remain retained until an explicit evidence-retirement policy exists. Nested supplemental/case/export/request provenance is checked as well as artifact references.

`garbage_collection_candidates` is only a preview. `delete_staging_candidate` locks reference/hold/run tables without waiting, repeats the checks, verifies the file through a no-follow descriptor and deletes only that exact staging child. A busy catalog returns a lock error for operator retry. Filesystem unlink cannot roll back with PostgreSQL: a crash after unlink leaves a harmless stale staging inventory row, never a missing published object; later inventories skip absent files. Do not write into abandoned staging while cleanup runs.
