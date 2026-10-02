# Fiscal Sentry detailed design

Design baseline: October 2, 2026. These specifications expand the [published architecture](../architecture/ARCHITECTURE.md) into module contracts. They describe proposed behavior; examples are contracts, not installed software or validated performance results.

The initial scope is a local pilot for one to five analysts, using the four verified HHS public releases. Implement a count-based investigation workflow first. Payment comparison, clinical analysis and probabilistic linkage remain gated by their input requirements.

| Document | Engineering decisions |
|---|---|
| [Data model](DATA_MODEL.md) | Identifiers, analytical grains, operational tables, integrity constraints and lineage |
| [Pipeline execution](PIPELINE_EXECUTION.md) | Asset interfaces, normalization, quality policies, retries, backfills and publication |
| [Detection engine](DETECTION_ENGINE.md) | Rule contracts, precise pilot calculations, eligibility, evidence and evaluation |
| [API and case service](API_AND_CASE_SERVICE.md) | Requests, authorization, idempotency, pagination, jobs and review transactions |
| [Analyst experience](ANALYST_EXPERIENCE.md) | Screens, loading/error states, case interactions and evidence displays |
| [Deployment and operations](DEPLOYMENT_AND_OPERATIONS.md) | Process boundaries, configuration, resource limits, observability and recovery |
| [Verification and delivery](VERIFICATION_AND_DELIVERY.md) | Traceable acceptance fixtures, benchmark protocol and implementation sequence |

## Design invariants

1. Every published result resolves to immutable input revisions and contributing physical source rows.
2. Unknown, suppressed, blocked and failed results never appear as measured zeros.
3. Different source datasets, provider roles and program scopes remain distinguishable.
4. A pipeline retry cannot duplicate a signal or replace a review decision.
5. Every case reads its pinned evidence version, including after a newer release is activated.
6. Monetary fields remain source diagnostics until a documented policy qualifies the specific population.
7. A signal is an investigation lead. The application does not infer criminal intent or send referrals automatically.

## Versioning and authority

These detailed documents govern the named module contracts. The architecture governs scope and module boundaries; [source evidence](../evidence/hhs-initial-review.md) records measured facts. If implementation reveals a conflict, revise the relevant contract and its acceptance fixture together rather than introduce a hidden exception. Each output manifest records `contract_version`, transform commit, policy/configuration hashes and dependency-lock hash. A breaking schema or interpretation change produces a new version and a new snapshot.

Open-source integration decisions remain in [the tool assessment](../architecture/OPEN_SOURCE_TOOLS.md). This design does not choose untested package versions. Resolve and qualify a compatible Dagster/dbt Core Python v1/dbt-duckdb/DuckDB set during implementation.
