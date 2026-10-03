# Epic 04 implementation record

Branch `feat/epic04` starts at `e67a0e3`, after Epic 03 merged to main.

## Story 04.1: deterministic physical row reader

`read_located_batches` streams each Parquet row group in order and assigns zero-based row-group, row-in-group and global physical coordinates before transformation. SHA-256 row identities include the pinned revision and authoritative group coordinates. Batch size does not affect identity. Original Arrow fields and schema metadata remain intact. Reserved locator column collisions and invalid revision/batch contracts are rejected; missing, corrupt and symlinked inputs fail visibly. The caller supplies an already verified, retained read-only revision.

D01 fixture: two identical `same` payloads in two one-row groups produce distinct identities at `(0,0,0)` and `(1,0,1)`. A seven-row fixture preserves all identities across batch sizes 1, 2 and 65536. Empty groups preserve the original group coordinate of the following row. Dataset, program, provider role, revision and original schema metadata survive extraction.

Verification: `.venv/bin/python -m pytest tests/unit/curation/test_reader.py --cov=fiscal_sentry.curation.reader --cov-branch --cov-fail-under=80 -q`: **17 passed, 95.45% branch-aware coverage**. Initial RED was the missing reader module. The full suite passed **240 tests, 90.97% branch-aware coverage** before this story was committed.

## Implementation decisions

- Reuse the clean dedicated checkout on the requested branch, following the prior epic workflow; cost if wrong: move the branch into an isolated worktree.
