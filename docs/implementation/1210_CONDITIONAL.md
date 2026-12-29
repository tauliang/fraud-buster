# December 10 conditional issue acceptance

This documentation-only acceptance package covers open issues #47, #48, #46, #49 and #52 on `feat/1210`. It records existing implementation and current checks; it introduces no product behavior, source qualification, human approval or live activation.

## Acceptance boundary and closure rule

The governing [shared execution contract, line 60](../plan/EXECUTION_CONTRACT.md#conditional-work) states:

> If prerequisites are absent, implement the explicit blocked path with synthetic fixtures and mark live activation deferred.

The same paragraph prohibits engineers from inventing peer/rate thresholds or probabilistic linkage policies. Each issue's external gate permits either qualifying the live capability or recording deferred activation while retaining the tested blocked path. The separate checkbox saying required source/context evidence is available and reviewed is **not satisfied for live use**. Completion of the deferred software path must not be reported as that evidence becoming available.

All five issues retain #43 as a live deployment/pilot dependency; #48 also depends on #47. The explicit conditional-work exception permits accepting their implemented, tested deferred paths while #43 remains open for its deployment, full-source pilot and independent-review requirements. It does not make those requirements complete. The monetary child deliverables #47/#48 are accepted here at that deferred software boundary. The existing implementation records and merged predecessor work establish the delivered model children #50/#51 and linkage children #53/#54. Final PR-tree verification and the per-issue disposition will be recorded in `1210_ACCEPTANCE.md`; no result in this file substitutes for an unexecuted check on later source changes.

## Current verification

Executed December 10, 2026 in the existing local Python 3.12 environment:

```sh
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest \
  tests/unit/quality/test_monetary_policy.py \
  tests/unit/features/test_monetary.py \
  tests/unit/models/test_experiments.py \
  tests/unit/models/test_evaluation.py \
  tests/unit/linkage/test_resolve.py -q -p no:cacheprovider
```

**105 passed in 5.29 seconds.** Two existing PyOD HBOS/scikit-learn estimator-tag deprecation warnings were emitted. No behavioral failures occurred.

From `web/`:

```sh
npm test -- --run src/features/monetary/MonetaryEvidence.test.tsx \
  src/features/linkage/LinkReview.test.tsx
```

**11 passed across two files in 2.16 seconds.** This verifies the monetary unavailable/metric/policy exhibit and linkage review component behavior.

The following combined database/unit attempt yielded **12 passing invalidation tests and 14 database setup errors**:

```sh
PYTHONDONTWRITEBYTECODE=1 \
  PATH="$PWD/.venv/bin:/opt/homebrew/opt/postgresql@16/bin:$PATH" \
  .venv/bin/python -m pytest tests/integration/linkage/test_review.py \
  tests/unit/pipelines/test_invalidation.py -q -p no:cacheprovider
```

The database assertions did not execute in that attempt. A separate bounded `initdb` diagnostic identified `could not create shared memory segment: Operation not permitted`, specifically `shmget`, in the sandbox. The 12 unit passes are valid; the 14 setup errors establish neither failing linkage behavior nor passing database acceptance.

The stable integrated run at `493a148` supersedes that sandbox-only attempt: **1,058 passed, five skipped, 89.49% combined statement/branch coverage in 466.99 seconds**, including the linkage database regressions and affected predecessor checks. The five optional container-lifecycle checks were exercised separately through the lifecycle validation described in [the operations acceptance record](1210_OPERATIONS.md). The earlier two date-sensitive case-test failures were corrected by deriving the evaluation cutoff from immutable review events while preserving rejection before the cutoff.

Nine additional guard tests then passed in **3.74 seconds**. Merging their coverage with the stable run, before any further production Python changes, measured campaign statement/branch coverage at **93.42% / 83.82%** and checkpoint coverage at **97.44% / 85.00%**. These are separate focused verification results, not a claim that 1,067 tests were executed as one full-suite run.

[Linux CI run 48583593224](https://github.com/tauliang/fraud-buster/actions/runs/48583593224) at `948d9d3` also completed successfully in both jobs, including Python, frontend coverage/build/browser checks and native Linux Compose lifecycle acceptance. The operations record retains its platform-specific results. The final PR-tree full-suite run after any subsequent follow-up changes will be recorded in `1210_ACCEPTANCE.md`; the results above apply to their stated revisions.

## Issue #47: Approval-bound monetary policies

Historical implementation: `0e879d1b9b4807c80be3ada030c870d5fea7610c`; shared corrections: `629abece6e711f06cde0cc681453591345f5c18a`. See [Epic 16 evidence](EPIC16.md), [monetary policy implementation](../../src/fraud_buster/quality/monetary_policy.py) and [policy fixtures](../../tests/unit/quality/test_monetary_policy.py).

| Issue criterion | Disposition and evidence |
| --- | --- |
| Specified interface, files and named assertions | Implemented. `qualify_monetary_policy(policy, evidence)` returns approved version or explicit blocked reasons. `test_trimming_extremes_alone_cannot_qualify_money` covers trim-only policy and missing service/program context. Strict scope validation rejects incompatible programs. |
| Step 3 interpretation/context requirements | Implemented at the operator boundary: exact scope/code, currency, units, payer, state, service context, denominator, signed adjustments and exclusion disclosure are required. Approved rates require their own readable, matching evidence. HCPCS/NDC scopes remain separate. |
| Assigned invalid/missing and scope/provenance fixtures | Passing in the 105-test run. Tests cover missing interpretation/context, unavailable/mismatched artifacts, expired approval, policy/scope changes, unsupported contracts and fixture evidence reused for live activation. |
| Historical behavioral RED, task commit and acceptance trace | Recorded in Epic 16: initial behavioral failures, subsequent passing checks and `Q01 monetary extension` with fictional scope/rate and approval provenance. The historical commit supplies Step 5 evidence; this audit does not reconstruct a new RED run against already implemented behavior. |
| Affected predecessor checks | The stable integrated run above passed the affected predecessor checks; final PR-tree results will be recorded in `1210_ACCEPTANCE.md`. |
| External blockers, contract changes and deferred activation | Documented in the design/runbook and retained here. No contract interpretation changes in this package. No authoritative live payment meaning, payable units/context/denominator or genuine authorized approval record has been supplied. |

**Closure disposition:** #47's conditional software is accepted as an implemented, tested blocked path under the explicit deferred-activation exception. #43 remains open for its live pilot requirements. Live monetary qualification remains deferred; final PR-tree verification is recorded separately.

## Issue #48: Comparable monetary feature and evidence

Historical implementation: `9788d9f3349df264bb59284059b80714a2a31d30`; corrections: `629abece6e711f06cde0cc681453591345f5c18a`. See [Epic 16 evidence](EPIC16.md), [feature implementation](../../src/fraud_buster/features/monetary.py), [feature fixtures](../../tests/unit/features/test_monetary.py) and [monetary runbook](../runbooks/monetary.md).

| Issue criterion | Disposition and evidence |
| --- | --- |
| Specified interface, files and named assertions | Implemented. `build_monetary_features(input_manifest, context)` emits qualified observed exposure or blocked output. `test_metric_class_and_population_are_explicit` verifies `qualified_observed_exposure` and null confirmed improper payment. |
| Reviewed/versioned comparison and no invented denominator | The existing design defines fictional `approved-unit-rate-v1`, using USD 2 solely as test data. Exposure-only mode leaves benchmark and difference null. No live peer population, rate, detector threshold or payable-unit interpretation is inferred from released claim lines. |
| Preserved semantics, metric separation and UI/export policy | The three-cell `E01/Q01 extension` yields source diagnostic `115.01`, qualified exposure `15.01`, benchmark `24.00` and signed difference `-8.99`. It retains a `-5.00` adjustment and excluded `100.00` cell, original locators and normalization differences. Exact policy is retained in immutable export and displayed in the read-only monetary component. |
| Assigned retry, version-change and partial-failure fixtures | Passing in the 105-test run. Retries preserve identities; changed policy alters the result; missing/corrupt evidence, replaced scope/pins, unavailable units/context and overflow fail visibly or remain blocked. Precision, cooperative deadline and staging-budget regressions also pass. |
| Historical RED, task commit, trace and predecessor checks | Recorded in Epic 16 and the commits above. Current monetary component checks and the stable integrated predecessor suite pass; final PR-tree verification is recorded separately. |
| External blockers and deferred activation | Live monetary catalog/API/case publication and full-source monetary capacity remain unqualified. No code or policy change is made here. |

**Closure disposition:** #48's conditional feature/evidence deliverable and its #47 software prerequisite are accepted under the deferred-activation exception. #43 remains open for its live pilot requirements. Live monetary qualification remains deferred; final PR-tree verification is recorded separately.

## Issue #46: Conditional monetary cohorts

The child-story implementation and correction commits are listed under #47/#48. The [iteration ledger](../plan/README.md) records implementation and deferred live monetary prerequisites; [Epic 16](EPIC16.md) retains the historical full regression, UI, browser and build evidence.

| Epic criterion | Disposition and evidence |
| --- | --- |
| Both task suites and affected predecessor checks pass, recorded | Both monetary task suites pass within the current 105-test run; three monetary component assertions pass within the 11 component tests. Historical predecessor results and the passing stable integrated run are recorded above; final PR-tree verification is recorded separately. |
| Demonstrate goal with synthetic/qualified inputs; mark missing live prerequisites blocked | Demonstrated by the explicit fictional arithmetic and policy traces above. Live authority and comparability prerequisites remain blocked; source amount and benchmark difference do not establish an improper payment. |
| Iteration ledger with commits, verification and blockers | Existing ledger links Epic 16 and story commits. This package adds current commands/results and preserves the blockers. |
| Detailed design/fixtures updated if interpretation changes; failed interfaces resolved | Existing monetary contract is in `DATA_MODEL.md` and its fixtures. This documentation-only package changes no interpretation; no failing conditional interface was found in the focused run. |
| Close after both children and exit criteria accepted | Both child software deliverables #47/#48 are accepted here with deferred live activation. The #43 live dependency remains open; the stable integrated suite passes and final PR-tree verification is recorded separately. |

**Closure disposition:** the conditional monetary implementation and both child deliverables are accepted with live activation deferred. #43's pilot requirements remain open. This disposition does not qualify live monetary comparisons.

## Issue #49: Conditional anomaly model experiments

Historical story commits: `ebff2a6060b48def02666b2a297d8d48d9d40d69` (#50), `ab8667858d6a798ac5c3baba62c9f24b7006a309` (#51); corrections: `3f6cd6fdcd9343234eb6118eb332d4dc722cd6d9`. See [Epic 17 evidence](EPIC17.md), [experiment fixtures](../../tests/unit/models/test_experiments.py) and [evaluation fixtures](../../tests/unit/models/test_evaluation.py).

| Epic criterion | Disposition and evidence |
| --- | --- |
| Both task suites and affected predecessor checks pass, recorded | Experiment/evaluation suites pass within the current 105-test run. They verify strict chronology, training-only preprocessing, row-set lineage, optional runtime lock, reproducible artifacts, baseline provenance, fixed-budget comparison and stale manual-decision rejection. The stable integrated run passed the affected predecessor checks; final PR-tree verification is recorded separately. |
| Demonstrate goal with synthetic/qualified inputs; mark missing live prerequisites blocked | Epic 17 records January training/February holdout, unchanged fitted transforms under changed holdout values and explicit baseline/model review metrics. Fixture recommendations never authorize production; missing reviews yield unknown metrics. |
| Iteration ledger with commits, verification and blockers | Existing ledger links Epic 17. This package adds current verification and the distinction below between its fixture interface and subsequent shadow research. |
| Detailed design/fixtures updated if interpretation changes; failed interfaces resolved | No interpretation changes here. Existing fixture tests pass; production promotion remains prohibited. |
| Close after both children and exit criteria accepted | Existing implementation records retain the accepted #50/#51 deliverables. The #43 live dependency remains open under the deferred exception; stable integrated checks pass and final PR-tree verification is recorded separately. |

### Legacy fixture interface and later qualified-source shadow adapter

Epic 17 and its runbook describe the legacy `models.fit_and_score` boundary: live execution is explicitly blocked. Later [Tryharder iteration 5](TRYHARDER_05.md) adds `investigations/model_runner.py`, a separate qualified-source shadow-ranking adapter with train-only transforms, pinned runtime/model metadata and sensitivity rankings. The [real-data record](../investigations/tryharder/README.md) documents complete source/count-feature qualification and partial scoring of 38 cohorts/758,648 observations before deliberate interruption. That partial operational check is not a complete accepted score-stage manifest or representative evaluation.

Consequently, historical statements that no live adapter existed must be read in their original fixture-interface scope. They do not erase the later research implementation. Conversely, the later adapter does not authorize enabling the legacy live boundary or promoting the research model. `investigations/evaluation.py` keeps the campaign in shadow; adequate verified benchmark, related-entity/temporal evaluation and actual independent reviewer outcomes remain unavailable. No human review is invented by this package.

**Closure disposition:** the conditional experiment implementation and its child software deliverables are accepted with live activation deferred. #43's pilot requirements remain open. Complete real evaluation and production promotion remain deferred; final PR-tree verification is recorded separately.

## Issue #52: Conditional enriched entity linkage

Historical story commits: `e09d0c2b9754d1274305cbb5f358d6d2f1e87624` (#53), `8285249967d0da049b4ee2ad76225bb30d96e779` (#54); retry corrections: `459994a7f508445555757b4a2414d8a42d6ac58a`. See [Epic 18 evidence](EPIC18.md), [linkage runbook](../runbooks/linkage.md), [resolver fixtures](../../tests/unit/linkage/test_resolve.py) and [database review fixtures](../../tests/integration/linkage/test_review.py).

| Epic criterion | Disposition and evidence |
| --- | --- |
| Both task suites and affected predecessor checks pass, recorded | Resolver tests pass within the 105-test run; linkage review component tests pass within the 11 component tests; 12 dependency invalidation tests pass. Historical database/concurrency evidence is in Epic 18. The stable integrated run above supplies current database and predecessor verification; final PR-tree verification is recorded separately. |
| Demonstrate goal with synthetic/qualified inputs; mark missing live prerequisites blocked | Fictional dated observations preserve exact NPI groups and missing identifiers; probabilistic candidates remain null with a named unavailable reason. Fictional proposals exercise authenticated scoped review, append-only decisions, versioned views, retries/conflicts, rollback and invalidation while preserving source identifiers and case evidence. |
| Iteration ledger with commits, verification and blockers | Existing ledger links the implemented fixture boundary and Epic 18; this package records current checks and retains the enrichment/policy gate. |
| Detailed design/fixtures updated if interpretation changes; failed interfaces resolved | No new interpretation. The existing resolver/review/invalidation contract and fixtures remain in place; no probabilistic model or inferred NPI is added. |
| Close after both children and exit criteria accepted | Existing implementation records retain the accepted #53/#54 deliverables. The #43 live dependency remains open under the deferred exception; stable integrated checks pass and final PR-tree verification is recorded separately. |

**Closure disposition:** the conditional linkage/review implementation and its child software deliverables are accepted with live activation deferred. #43's pilot requirements remain open. Source-authoritative, dated enrichment with multiple independent attributes and a reviewed linkage policy remain unavailable. Splink/live candidate generation and analytical activation stay deferred; final PR-tree verification is recorded separately.

## Source and authority prerequisites retained

Pinned HCPCS/NDC sources, their adapters and full-source count qualification are available evidence. Their documented spending schemas do not supply payable units, payer, state and service context; source-payment meaning and signed adjustment interpretation remain unresolved. Neither extreme-value trimming nor count eligibility qualifies money.

The real-data record includes a pinned current OIG exclusion snapshot; the configured NPPES URL is a discovery source. Current snapshots and registry context do not establish complete historical eligibility, dated multi-attribute linkage authority or independent case review. Official-source discovery and bounded acquisition can proceed separately, but a URL or an available file does not itself satisfy interpretation/approval gates.

No product changes, new business thresholds, qualified monetary policy, probabilistic activation, model promotion or real human-approved outcome are asserted in this acceptance package.
