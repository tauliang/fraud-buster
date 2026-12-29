# Story #79 — Out-of-core source qualification

Implemented descriptor-safe full-source hashing/schema checks, stable publisher coordinates, full-visible-grain hashing, recursive partitions, duplicate quarantine, disjoint row accounting, closed completion manifests and verified restart checkpoints. Raw columns, including nonfinite amounts, remain unchanged in immutable external Parquet. The legacy bounded ledger is unchanged; a separate partition validator is provided.

Verification: `python -m pytest tests/integration/investigations/test_curation.py tests/unit/investigations tests/unit/quality --cov=fraud_buster.investigations --cov-report=term-missing -q`: 76 passed, 94.62% investigation coverage. RED included missing curation/partition validation and the unenforced memory-budget regression. Tests include cross-publisher-group duplicates, recursive splitting, corrupted checkpoints, changed parent bytes, exact canonical locator identity and the process-memory guard.

Whole-population acceptance is separate from these fixtures. The actual four sources and 238,015,729-cell HCPCS execution must be recorded by the campaign before claiming this story's real-data acceptance. No fraud finding is claimed by successful curation.
