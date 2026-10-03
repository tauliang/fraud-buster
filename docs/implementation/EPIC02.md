# Epic 02 implementation record

Branch: `feat/epic02`, based on `main` at `a36a1b0` after Epic 01 merged.

## Story 02.1: catalog migrations and revision repository

`migrations/001_catalog.sql` creates the seven planned operational tables plus append-only revision observations. Keys, foreign keys, status/size/hash constraints and triggers protect original provenance, completed artifacts and ready snapshots. Channels accept ready snapshots and require a one-step generation advance; callers still use a generation predicate for compare-and-swap.

`register_revision` validates a versioned input shape, verifies the integrity attestation and known expected size, then transactionally registers the artifact/revision and appends an observation. Dataset plus whole-artifact SHA-256 determines identity. Later labels and mapping/scope observations remain separate; the initial provenance is retained. Caller transactions can roll back registration. Concurrent registration returns one revision with both observations.

D02 acceptance fixture: `synthetic-hcpcs`, 128 bytes, hashes `a…a` and `b…b`, schema/mapping version 1, release label `first`. A new label preserves the first revision ID; new bytes change it. Original Medicaid/billing/pinned scope is retained after a Medicare/servicing observation. Direct SQL tests reject mutation, duplicate identity, dangling references and invalid generations.

Verification: Python 3.12.14, PostgreSQL 14.23; `python -m pytest tests/integration/catalog/test_revisions.py --cov=fiscal_sentry.catalog --cov-branch --cov-fail-under=80 -q`: **22 passed, 94.67% branch-aware catalog coverage**. Initial RED run failed on the absent catalog module. Tests use an isolated temporary cluster and schema; CI uses the official digest-pinned PostgreSQL 14.23 image.

## Implementation decisions

- Reuse the clean checkout on the requested branch. Cost if wrong: move the branch to an isolated worktree.
- Registration accepts caller-attested whole-file verification and checks known lengths. Transfer hashing belongs to iteration 03; an unknown expected size remains null, never zero. Cost if wrong: revise the registration boundary before ingestion ships.

Story 02.1 pushed commit: `0674e0d`.

## Story 02.2: immutable local artifact repository

`commit_artifact` streams a closed regular file in chunks no larger than 1 MiB into a private copy under the publication root. It verifies the complete SHA-256, makes the copy read-only and fsyncs it before atomically linking the hash name without overwriting. All publication descendants are opened relative to pinned directory descriptors with symlink following disabled. Temporary objects are removed on success and failure. Existing matching objects are verified and reused; corrupt objects fail visibly and remain untouched. Independent copying prevents later source mutations from altering published bytes.

`verify_artifact` validates the version-1 manifest and its exact root-relative content address, then streams the stored file to check both hash and length. Unavailable, malformed, escaped or corrupt objects return false. The manifest's root must come from trusted catalog context; it does not confer authorization. POSIX local storage is supported; object-store support remains iteration 15.

E02 storage basis: a 19-byte `synthetic evidence` fixture is published and verified, repeated publication returns the same manifest, changed bytes receive a different URI, and an incorrect expected hash preserves the first object. Fixtures also cover simultaneous writers, namespace/object symlinks, corrupt existing bytes, a 3,000,000-byte streaming copy and interrupted publication.

Verification: `python -m pytest tests/unit/storage/test_artifacts.py --cov=fiscal_sentry.storage --cov-branch --cov-fail-under=80 -q`: **23 passed, 95.52% branch-aware storage coverage**. Initial RED run failed on the absent storage module. An integration fixture registers a physically published artifact in PostgreSQL and verifies that changing its source leaves catalog provenance and published bytes intact.

Full-suite verification: **166 tests passed, 96.86% branch-aware coverage**. The first combined run exposed an actual concurrent-insert race: deduplication targeted the content-hash index while the primary-key index could still conflict. Registration now handles all unique conflicts and validates the resulting existing record. A conflicting-URI regression also reproduced a raw database error before the fix and now returns IntegrityFailure with no partial registration.

Story 02.2 pushed commit: `2ac7124`.

Independent whole-branch review approved the implementation with no findings. The reviewer independently ran 23 storage tests and 24 PostgreSQL integration tests. Both story pushes passed Linux CI: [Story 02.1](https://github.com/tauliang/fiscal-sentry/actions/runs/37081303001), [Story 02.2](https://github.com/tauliang/fiscal-sentry/actions/runs/37081524048). No review findings were deferred and no iteration prerequisites remain blocked. Live ingestion, shared application access and deployment remain outside this iteration.
