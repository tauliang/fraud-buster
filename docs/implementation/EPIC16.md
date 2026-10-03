# Epic 16 implementation evidence

Branch `feat/epic16` starts at main `d7a79243de572426cfc19d05e578aab26bf680eb`, after Epic15 PR69 merged. Epic #46 contains stories #47 and #48. The live monetary prerequisites remain unresolved; fictional approvals and unit rates prove software behavior only. No raw datasets, private approvals or generated reports are committed.

## Story 16.1: approval-bound monetary policies

Q01 monetary extension uses a fictional HCPCS/Medicaid billing population, exact code A0001, signed USD interpretation and externally described fictional units/payer/state/context. The versioned approved-unit-rate comparison is documented in the data-model design; its USD 2 test rate has no live authority. Trimming extremes, missing comparability context, mismatched policy/scope, expired approval, missing methodology/rate artifacts and using fixture evidence for live activation all return explicit blocked reasons. Reviewer authority is supplied by trusted operator configuration, never by an HTTP request. An approval binds the exact policy and scope plus readable content-addressed supporting evidence.

Behavioral RED: 14 assertions failed against the initial scaffold; GREEN: those 14 passed. A supplemental strict-contract regression caught Boolean version acceptance and passed after requiring a strict integer. Final focused tests: 127 quality/curation tests passed, 96.36% policy coverage. Full predecessor suite: 716 passed, 92.12% branch-inclusive coverage; the supplemental focused policy suite has 17 tests. Baseline before implementation: 700 passed.

## Story 16.2: comparable monetary feature and evidence

E01/Q01 extension requalifies the operator's policy, matches resolved input/policy/revision identities, verifies immutable source facts and independently replays the complete monetary quality ledger. It preserves all original row locators and signed amounts. No denominator, peer population, rate or detector threshold is inferred from public claim lines. Exposure-only policies leave benchmark and difference null; observed exposure and benchmark difference never establish confirmed improper payment.

The three-cell fictional fixture yields source diagnostics **115.01**, qualified exposure **15.01**, approved-unit benchmark **24.00**, and a separate signed difference **-8.99** USD. It retains the **-5.00** adjustment and an excluded **100.00** invalid-count cell. Two of three original cells are selected; all three original representations and exclusion locators remain in the immutable JSON evidence export. The first cell's 20.005 original rounds to 20.01 with a -0.005 difference. The exact policy is displayed in the read-only browser exhibit and included in the export. Current count-snapshot data health remains blocked for money by default; live monetary API/catalog/case activation is deferred.

Behavioral RED: six feature fixtures failed against the scaffold, then passed. Additional RED→GREEN regressions caught a per-group DECIMAL overflow despite a finite overall total and runtime budgets changing an otherwise identical immutable artifact. Fifteen feature tests now cover arithmetic, no default benchmark, unchanged retry identities, changed policies, inaccessible evidence, scope/version tampering, unavailable units/context, normalization mismatch and empty selected populations. Three browser component assertions failed against the scaffold and then passed.

Full local Python verification: **732 passed, 92.12% branch-inclusive coverage**. Browser unit suite: **70 passed**, 97.32% statements / 94.57% branches; the new monetary component has 100% statements / 84.61% branches. All **seven browser workflows passed** against the local API and PostgreSQL. The web build and compatibility check for 127 Python packages passed. Git's tracked-source audit remains empty for Parquet/Arrow/Feather/CSV/TSV/DuckDB files. No live monetary amounts, investigator judgments or pilot promotion are claimed.

## Final review and corrections

One fresh whole-branch review found two Important issues: fixed 80-digit arithmetic could round a very precise accepted unit value across a cent boundary, and a deadline that expired after the final Parquet batch could still publish completion. Both were accepted at that severity. A demonstrated staging-budget breach was also treated as an Important resource boundary in the same fix pass. No Critical or Minor findings were raised and no re-review was requested.

Behavioral RED: five regressions failed for exact cent rounding, deadline expiration after replay/during calculation/after storage commit, and cumulative staging beyond the configured spill limit. GREEN: operand-derived decimal precision, cooperative checks through final completion and pre-write scratch accounting made all five pass. Supplemental RED→GREEN guards bound rate/unit encoding and exponents without inventing a business threshold. The 0.0024 followed by 100 nines unit fixture at USD 2 must produce **0.00** for the first cell, not 0.01; total benchmark remains **4.00**. All 39 focused policy/feature fixtures passed after corrections.

## Rulings and costs

-  Reuse the clean dedicated checkout on requested feat/epic16 from origin/main d7a7924 — Epic15 PR69 has merged and this matches the established workflow — cost if wrong: concurrent branch work requires another checkout.
-  Exercise a documented fictional approved-unit-rate comparison without a live business threshold — no justified live peer denominator exists; fixture parameters are test data only — cost if wrong: a live comparison needs separately reviewed denominator/rate evidence before activation.
-  Keep monetary results in a separate artifact/read-only exhibit namespace while current live API and case publication stay gated — existing count cases must retain their frozen evidence and no live monetary prerequisites exist — cost if wrong: live monetary catalog/API integration requires a separately qualified activation.
-  Keep live payment interpretation, units and rate authority blocked without external evidence — reviewer declined to judge deferred prerequisites and fictional qualification is authorized — cost if wrong: operators must obtain and qualify the authoritative records before live use.
-  Add no live business threshold — reviewer declined to judge it because this extension is arithmetic, not an anomaly rule — cost if wrong: anomaly detection requires a separately reviewed threshold.
-  Retain the trusted-operator approval boundary without a new HTTP endpoint — reviewer declined authentication/creation permissions outside this interface — cost if wrong: hosting must restrict approval creation to authorized reviewers.
-  Defer live monetary API/catalog/case publication and preserve the separate namespace — reviewer declined the expressly recorded integration gate — cost if wrong: live investigators need separately qualified integration.
-  Do not claim full-source scalability or a hard process-memory ceiling — reviewer did not establish a real breach; the Arrow quarter-budget check is a heuristic and Python/JSON allocations are not measured — cost if wrong: live capacity needs process-level memory qualification.
-  Interpret spill_mb as the cumulative private JSON staging ceiling and enforce it — reviewer demonstrated completed output exceeding that declared bound; staged JSON consumes scratch space — cost if wrong: operators must raise the budget for larger legitimate exports.
-  Use cooperative deadline checks around reads/calculation/publication, not a claim of immediate blocking-I/O interruption — reviewer declined undefined local cancellation semantics — cost if wrong: hosting must provide a killable job deadline for stuck filesystem operations.
-  Validate deployment and complete suites ourselves before PR — reviewer ran only targeted reproductions — cost if wrong: final local verification and CI rerun after the existing billing restriction remain necessary.

## Final verification

**739 Python tests passed with 92.13% branch-inclusive coverage**, after the single review-fix pass. Monetary features have **92%** coverage and policy qualification **97%**. All decimal/deadline/staging regressions passed after failing on the prior implementation. No Minor findings were deferred.

The unchanged browser implementation passed **70 tests** with 97.32% statement / 94.57% branch coverage, plus **seven real API/PostgreSQL browser workflows**. The web build and updated backend image build passed. All 127 installed Python packages are compatible. Tracked raw-source exports remain absent. Story commits were pushed independently: `0e879d1` and `9788d9f`. Live activation, external monetary authority, full-source scaling and hard process-memory guarantees remain unqualified as described above.

[PR #70](https://github.com/tauliang/fiscal-sentry/pull/70) targets main. Final corrections: `629abec`. [GitHub CI run 37142691131](https://github.com/tauliang/fiscal-sentry/actions/runs/37142691131) executed zero steps: the check annotation reports recent account payments failed or the spending limit needs increasing. This is an external runner blocker; rerun CI after it is resolved. Passing local verification is recorded above.
