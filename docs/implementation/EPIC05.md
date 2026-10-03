# Epic 05 implementation record

Branch `feat/epic05` starts at `25ac32d`, after Epic 04 merged to main.

## Story 05.1: quality checks and duplicate-grain diagnostics

`build_ledger` assigns one primary exclusion per source row using the design's precedence, while retaining all overlapping flags and complete physical locator manifests. Spending-grain repetitions produce diagnostics and remain unresolved; enrollment repetitions retain both rows. Counts, nulls, source-policy suppression thresholds and beneficiary/line consistency are checked separately from amount fitness. No missing public cells are reconstructed.

Identifier categories are calculated once per distinct typed identifier and reused across roles. Numeric values cannot borrow the classification of an equivalent string. Rows must belong to an explicit dataset/program/role/revision/cohort scope with valid physical identities; repeated locators and out-of-scope rows are rejected. Policy changes and upstream failures remain in the assessment identity. Source suppression methodology is explicit; missing methodology is not evaluated rather than silently assumed.

Q02/Q03/Q04 fixture: four rows include one overlapping invalid period/count/identity, one qualified row and two repeated spending-grain rows. Input 4 = selected 1 + invalid period 1 + unresolved duplicates 2. Additional count/identity flags stay overlapping. Fictional identifiers exercise every category, and repeated enrollment records remain selected. Count/suppression failures are reported as failed checks. Cache-type and suppression-check regressions failed before their fixes, then passed.

Focused verification: `.venv/bin/python -m pytest tests/unit/quality/test_ledger.py --cov=fiscal_sentry.quality --cov-branch --cov-fail-under=80 -q`: **23 passed, 90.10% branch-aware quality coverage**. Initial RED was the missing quality module. The full suite passed **313 tests, 91.34% branch-aware coverage** before this story was committed.

## Implementation decisions

- Reuse the clean dedicated checkout on the requested branch; cost if wrong: move the branch into an isolated worktree.
- Bound the materialized cohort ledger to 100,000 rows by default, with an explicit policy override. Locator manifests are complete; an oversized population fails without a partial assessment. Cost if wrong: measure and raise the cohort budget or introduce an out-of-core ledger before full-source qualification.
