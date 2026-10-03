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

## Story 10.2: pinned case exports

Acceptance freezes the case version and ordered event sequence under the case lock. Each job stores its canonical basis hash; workers use only that basis, not a mutable current case or active snapshot. Completion verifies each original analytical bundle, creates a sanitized immutable JSON audit package and commits the artifact reference atomically. Safe failures retain a failed state and null artifact. PostgreSQL guards accepted bases and completed jobs. Downloads repeat scope checks, verify artifact hashes and append an audit record.

C04: request at case version/event sequence 4, then append a note at version 5. The built package contains four events and the version-four note, while status discloses current version 5. A later export gets a distinct job.

E02: tamper with a synthetic bundle file after export acceptance. Build records integrity_failure and no artifact, download is unavailable and retries retain the failure. Missing completed export bytes also fail integrity verification; no download audit is recorded for denied scope.

A02: signed synthetic identities create a case through HTTP, read case/events, append a note, receive 412 for stale edits, request a durable export, build it and retrieve version 2 through an authenticated no-store endpoint. An identity with no scope receives 403. JSON fields cannot spoof actor or bypass strict schemas. Concurrent export requests record one job; outer rollback records no additional job.

Source references retain the original revision and publisher identity. That behavioral assertion failed first when the export contained only retention artifact hashes, then passed after reading the verified source manifest. Activation of the clean snapshot preserves the prior case's configuration, evidence and snapshot identities.

6. Export immutable JSON audit packages containing events, source references, bundle manifests and file hashes through authenticated download. Cost if wrong: offline binary exhibits need a versioned packaging extension.
7. Serialize local export builds under the PostgreSQL job-row transaction so crashes roll back claims. Cost if wrong: long builds hold row locks; shared worker orchestration and capacity need qualification.

The deployment must invoke the export worker and retain authoritative evidence. No shared daemon or external referral service is provisioned. Failed jobs remain explicit; operator recovery can reset a failed job to queued after repairing its dependency, preserving the accepted basis.

Focused Story 10.2 verification after download tamper regression: **42 case/export tests passed, 92.20% branch-aware coverage**, with every new module above 80%. Download now verifies both the completed JSON artifact and the original pinned evidence; evidence tampered after completion raises IntegrityFailure and creates no success audit.

GitHub Actions run 37127392810 for Story 10.1 was refused before runner allocation: the account reports failed recent payments or a spending limit requiring attention. It ran no test steps. Local verification continues; this account-level prerequisite must be repaired to run hosted CI.

Story 10.2 final full verification: `python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q` passed **583 tests in 105.10s, 91.89% branch-aware overall coverage**. Focused case/routes suite passed 42 tests at 92.20%; every new module exceeds 80%. `uv pip check`: 110 compatible packages. Story 10.1 commit: `c56539904f65291507373c2620a4f31ca0615fb3`.

## Independent review and fix pass

The whole-branch reviewer found three Important issues and no Critical/Minor findings. Seven regressions failed before the single fix pass, then all 49 case/export tests passed at 92.66% branch-aware coverage, every new module above 80%:

- Corrupt evidence before either readiness request or reviewer approval now raises IntegrityFailure, preserving version and recording no approval.
- Hyphenless/uppercase UUID aliases for the current case cannot close it as its own duplicate.
- Export event deltas contain each decision once, alongside one historical case projection. Acceptance checks database UTF-8 sizes before fetching state/history; oversized requests create no job. Workers check basis size before fetching and use streaming JSON with a byte limit, returning a recorded capacity failure with no artifact.

Operator ceilings stay at 100 MiB and may be lowered, never raised by client JSON. The reviewer is not rerun; the regression suite verifies the fix pass.

The reviewer's five declined-to-judge behaviors were ruled on in order:

8. Shared throughput, daemon supervision and distributed scheduling remain deployment qualification. Cost if wrong: qualify those integrations before shared release.
9. Offline binary embedding stays outside the JSON audit package. Cost if wrong: add a versioned offline exhibit format.
10. Live-source analytical qualification and referral delivery stay outside Epic 10; readiness sends nothing. Cost if wrong: qualify live findings and human referral processes before use.
11. A retention sweeper remains future work; deployment retains referenced storage and catalog chains. Cost if wrong: qualify hold/reference inventory before any deletion.
12. Export POST retries replay the original queued acceptance identity; GET reports current durable state. Cost if wrong: clients must refresh status to distinguish replay from a fresh job.

Story 10.2 commit: `46176426d74a527065588fb63278b7ce67d853cc`. Its hosted CI run 37127817276 was also refused before runner allocation for the same account billing/spending issue.

Final post-review verification: **590 tests passed in 103.93s, 91.94% branch-aware overall coverage**. Focused cases/routes: **49 passed, 92.66%**, every new module above 80%. All three review findings are fixed; none are deferred. The full suite includes affected authentication, request/job, publication, immutable-artifact and analytical regressions. The locked test-client deprecation warning remains.
