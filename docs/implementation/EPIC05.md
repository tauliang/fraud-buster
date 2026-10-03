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

Story 05.1 pushed commit: `2cab4d9`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37084941776).

## Story 05.2: capability decision service

`evaluate_capability` validates the ledger identity, conserved counts and complete disjoint primary row sets, then emits a deterministic available/exploratory/blocked decision with scope, input identity, coverage and policy basis. Invalid population manifests are rejected even if an upstream producer recalculates their outer hash. Essential structural/conservation/locator/scope failures, upstream failures and unresolved spending-grain duplicates block decisions. Invalid source values remain explicit excluded populations rather than fabricated successful scans.

Count history uses HCPCS billing scope and declared suppression methodology; monetary uncertainty does not veto its qualified count rows. Monetary comparisons require their own qualified ledger plus a matching reviewer policy, interpretation/adjustment/cohort/denominator/unresolved-value basis, explicit run timestamp, unexpired approval and readable hash-verified evidence. A count ledger cannot substitute for a monetary population. Unknown reference history is exploratory; inaccessible reference inputs are blocked. Scope changes and unknown filter/override fields cannot bypass gates.

Policy approval, evidence roots and run time are trusted pipeline configuration, not analyst request parameters. This component records and checks that basis; authentication of reviewers belongs to the later API boundary. No live monetary or enrollment methodology is qualified by these synthetic tests.

Migration `002_quality_payloads.sql` adds complete assessment/decision payload references without rewriting legacy records. New repository writes verify and publish the complete source-issue JSON artifact before an atomic catalog transaction. PostgreSQL stores compact quality summaries and full compact capability decisions; physical locator arrays and duplicate groups stay in the artifact. Existing immutable triggers preserve both results. Matching retries reuse IDs; conflicting immutable keys fail. A failed transaction can leave a complete orphan artifact for later reconciliation, but cannot partially register results. Legacy assessments lacking a verified payload are unavailable through `read_quality_issues`.

Q01 fixture: one fictional HCPCS row has valid counts and unresolved money. Count status is available and monetary status is blocked. A separate synthetic, explicitly qualified monetary population becomes available only with a matching unexpired policy and readable evidence. Unknown reference matches remain exploratory, structural failure blocks, policy changes produce new identities, and deleting review evidence blocks availability. Six real PostgreSQL fixtures cover retries, retained decisions, key conflicts, rollback, missing artifacts and tamper rejection.

Verification: the full suite passed **338 tests, 91.34% branch-aware coverage**. Every new module exceeds 80%. The focused quality/catalog suite initially passed 41 tests with 87.39% coverage; seven additional validation/approval tests subsequently passed in the full suite. Final review follows after the story commit.

Story 05.2 pushed commit: `f6a27bb`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37085308123).

## Final review and verification

One fresh whole-branch review found two important issues and no critical or minor findings. Three regression cases failed before the fixes and then passed: count and monetary assessments now coexist and retry in either persistence order, and a failed suppression check blocks count eligibility even when a qualified subset remains. Assessment scope includes capability; monetary approval still covers the capability-independent root population.

The complete final suite passed **341 tests with 91.36% branch-aware coverage**. Every new module exceeds 80%: quality contracts 85%, ledger 91%, validation 93%, eligibility 93%, and catalog persistence 87%. Tests use synthetic policy/evidence and real local PostgreSQL; unavailable live qualification prerequisites remain blocked.

Review decisions: reviewer authentication stays at the later API boundary (cost if wrong: add authority and analyst authorization before external deployment); full-source execution retains the explicit bounded-cohort contract (cost if wrong: measure a larger budget or implement an out-of-core ledger before qualification); ordinary invalid-count exclusions may leave a qualified subset with disclosed coverage (cost if wrong: tighten policy and publish new assessments). Failed suppression checks block eligibility.
