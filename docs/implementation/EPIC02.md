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

Story 02.2 and the final review are in progress. Live ingestion and deployment are outside this iteration.
