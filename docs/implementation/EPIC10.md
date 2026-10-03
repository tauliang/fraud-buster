# Epic 10 implementation record

Branch `feat/epic10` starts at `ec45cc0` after Epic 09 merged. Stories #29 and #30 implement the existing case service design against synthetic data.

## Story 10.1: transactional case commands

Migration 005 adds case projections, pinned attachments, immutable events, reviewer approvals and export records. Creation serializes principal/key retries with PostgreSQL advisory locks. Commands lock the case row, check data scope and review authority, deduplicate command IDs/body hashes, compare versions and append an event with the resulting state in the same transaction. Outer caller transactions retain rollback control. Events and attachments cannot be changed through SQL updates/deletes.

C01: two real concurrent PostgreSQL connections submit notes at version 1; one returns version 2 and one raises StaleVersion, leaving exactly two events including creation. Unauthorized editors receive Forbidden before a version check.

C02: a fictional assigned analyst requests readiness from in_review; the same subject holding analyst and reviewer roles cannot approve. A distinct scoped reviewer approves the pinned hash. Creation and command retries return the original state without adding events; changed bodies conflict.

C03: notes and attachments change the material basis. A note at ready_for_external_review returns the case to in_review, clears readiness and invalidates the previous approval. Assignment stays audited without changing the basis. Reopen retains the prior disposition in immutable history. Selected supporting evidence is included in readiness hashes; the regression first failed when that evidence selection was omitted.

Focused verification: 30 tests passed, 90.49% branch-aware case coverage; every new module exceeds 80%. Initial scaffold failed on absent cases module. Full-suite evidence and commits follow below.

## Rulings

1. Reuse the clean dedicated checkout on the requested feature branch, consistent with preceding iterations. Cost if wrong: concurrent local branch work needs another checkout.
2. Use migration 005_cases_events.sql because 004 already owns requests/outbox. Cost if wrong: consumers must use sorted migrations rather than the proposed 004 filename.
3. Check edit authorization before exposing stale-version status, as the design specifies. C01 uses an authorized stale assignee. Cost if wrong: unauthorized editors get 403 rather than 412.
4. Treat every note as a material assertion, and define evidence references as attached bundle IDs. Dispositions are no_issue, duplicate, insufficient_evidence, further_review and referred. Cost if wrong: clients must revise that vocabulary, and routine notes require repeated readiness review.

## Deployment limits

Fixtures use signed fictional identities, an isolated PostgreSQL schema and immutable synthetic HCPCS evidence. This does not qualify live-source fraud findings or a shared deployment. No external referral or messaging is performed.

5. Change the predecessor publication check from absence of the case table to absence of case rows. Epic 10 intentionally introduces that table. Cost if wrong: only the obsolete schema assumption changes; analytical publication still must not create human decisions.

Story 10.1 full verification: `python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q` passed **571 tests in 100.84s, 91.79% branch-aware overall coverage**. One locked Starlette/httpx test-client deprecation warning remains. The publication schema-assumption failure was corrected and the full suite rerun successfully.
