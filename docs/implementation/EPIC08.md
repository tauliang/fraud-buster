# Epic 08 implementation record

Branch `feat/epic08` starts at `97f518d`, after Epic 07 merged. “Epic 00” in the request is treated as a typo for Epic 08, consistent with the branch name and iteration sequence, after the optional clarification window.

## Story 08.1: recomputable evidence packaging

`package_evidence` checks the candidate against the pinned snapshot, count-input ledger/capability, original Parquet physical rows, reviewed mappings and normalization policy. It independently aggregates original qualified counts and reproduces the exact growth trigger. Raw nonfinite amounts remain original evidence and do not enter count arithmetic.

Every closed payload file is content-addressed. The canonical completion payload excludes its own bundle ID and separately hashed manifest-file artifact. Source, typed-facts, monthly and lineage dependencies are retained. The complete 1,080-row synthetic window retains full physical evidence while the preview is limited to 1,000 rows. Frozen reproduction is independent of private build-directory retention.

E01/E02: the real source → normalization → dbt → R001 fixture reproduces the 2018-09 trigger exactly, retains dataset/program/billing/snapshot context, and rejects changed counts, row-set hashes, mappings, source identities, forged frozen calculations and missing payloads. Identical inputs produce identical bundles.

RED: evidence module absent; a subsequent build-cleanup assertion exposed root validation before relocation and failed before its correction. Focused command `python -m pytest tests/integration/evidence/test_bundles.py --cov=fiscal_sentry.evidence --cov-branch --cov-fail-under=80 -q`: **21 passed, 87.93% branch-aware coverage**. Full suite command `python -m pytest --cov=fiscal_sentry --cov-branch --cov-fail-under=80 -q`: **446 passed, 91.53% coverage**.

The new strict schema module and shared synthetic fixture implement required contracts and are included with this story. No raw or generated data is committed.
