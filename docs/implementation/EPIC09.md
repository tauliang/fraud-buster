# Epic 09 implementation record

Branch `feat/epic09` starts at `e871940`, after Epic 08 merged. Stories #26 and #27 implement the authorized API and durable-job design using synthetic fixtures.

## Story 09.1: read API and authentication boundary

`create_app` composes authenticated routes and a PostgreSQL-backed catalog reader. Shared mode requires RS256 signatures from the configured issuer/key resolver, matching audience, expiry and explicit application role and dataset/program/provider-role/cohort scopes. The default resolver uses an HTTPS JWKS endpoint with a bounded cache and five-second network timeout. Local identity requires explicit configuration and both a loopback binding and client address.

Read operations expose dataset revisions, quality/capability states, published leads and evidence, qualified monthly history and run status. Pagination signs snapshot, filters, priority-sort version and last immutable rank. Changing a channel does not change the snapshot used by subsequent pages. Lead limits are 1–100; history spans at most 120 months. Missing/suppressed months retain null plus a reason, and payment diagnostics remain unqualified. Artifact roots and URIs are removed from responses. Safe errors carry server-generated request IDs.

A02 acceptance: the original-backed HCPCS `fictional` Medicaid billing fixture publishes two leads. An authorized analyst pages those leads after a clean snapshot activates. A different program or empty scope receives 403. Invalid issuer/audience/expiry/signature and HMAC tokens receive 401. Missing evidence returns an integrity failure; closed catalog connections return safe retryable 503. Dataset fixtures register revisions through the real repository before publication.

RED: missing JWT dependency, then absent API module during initial scaffold. Behavioral tests then caught internal artifact root/URI leakage and the monthly read's incorrect artifact projection; these failed before correction. Focused suite: **21 passed, 93.11% branch-aware API coverage**. Full regression: **494 passed, 91.57% branch-aware overall coverage**. A test-client deprecation warning comes from the locked Starlette/httpx integration and does not affect acceptance.

## Implementation decisions

1. Reuse the clean dedicated checkout and requested branch, following the established epic workflow. If unsuitable, move changes to an isolated worktree.
2. Use migration 004 because 003 already exists. If numbering differs, rename before deployment.
3. Continue from the existing written design and iteration plan authorized by the explicit implementation request. If requirements differ, revise against the clarified requirements.

## Story 09.2: outbox submission and bounded query jobs

Migration 004 adds immutable request identities, outbox dispatch leases and bounded query-result records. Acceptance uses real PostgreSQL transactions/advisory locks, a unique principal/endpoint/key and the original response. Rule configurations and source identities are resolved at acceptance. Query IDs pin snapshots, scope and template versions. Qualified analysis/reference failures remain blocked or visibly failed.

A01/P01/O02 acceptance: simultaneous submissions return one request and one outbox row; outer transaction rollback leaves neither. Changing a snapshot or canonical body under the same key conflicts. Browser disconnection does not cancel the durable query. The real Dagster synthetic job runs once after a lost acknowledgment; a repeated dispatcher reconciles its deterministic run. A replaced lease cannot acknowledge the request. Pending cancellation is immediate; cancellation while running is acknowledged before publication and drops any newly built result reference. Published result and accepted-input mutation are rejected by PostgreSQL triggers.

The original-backed history query returns ten rows with January/March counts 20/24. A three-row operator bound returns partial with 20, 22, 24. A 200-byte bound also returns explicit partial output. Contributing-cell extraction retains all nine source rows and revision/physical coordinates. The one-hop neighborhood yields the synthetic servicing NPI 1000000004 (CMS-prefix Luhn sum 30) with 701 released lines. Arbitrary SQL, injected NPI values, unknown fields and client resource overrides fail before a request is recorded. Denied owners/scopes cannot retrieve results. Missing input/output artifacts and expired execution budgets produce named failures; a long real DuckDB aggregate is interrupted by the executor deadline.

RED: absent jobs module at initial scaffold. Cancellation-during-dispatch and immutable execution conflicts then failed behaviorally before their fixes. Full-config and monthly-history scope assertions failed before pinning the complete configuration and returning cohort/program/coverage. Focused API/job suite before the final three acceptance tests: **54 passed, 92.13% branch-aware coverage**, every changed module above 80%. Full regression: **530 passed, 91.72% branch-aware overall coverage**. `uv pip check`: **110 installed packages compatible**.

Additional decisions, in order:

4. Resolve logical keys through existing reviewed publisher dataset IDs because canonical source revision IDs use publisher IDs. If incorrect, revise the mapping and requalify API fixtures.
5. Define relationship neighborhood as one-hop qualified HCPCS billing-to-servicing counts. If requirements differ, version and revise the template contract.

## Deployment limits

No live identity-provider claim mapping, shared HTTP deployment or private Dagster daemon is provisioned by this iteration. Deployment supplies the configured identity authority, cursor secret, persistent Dagster instance/job and submission adapter. Integration qualification uses signed synthetic identities, isolated PostgreSQL, real local Dagster execution and immutable synthetic Parquet/DuckDB artifacts. It does not claim live-source investigation findings or full-source query capacity. Large scans exceeding the pilot budget remain unavailable rather than returning a clean result.
