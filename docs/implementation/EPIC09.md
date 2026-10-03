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
