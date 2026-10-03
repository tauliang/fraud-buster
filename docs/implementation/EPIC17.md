# Epic 17 implementation evidence

Base: `77bf811eea99791e3a67bbb7015682431be75338` from `origin/main`, including merged Epic 16 PR #70. Branch: `feat/epic17`. Stories: #50 and #51; parent #49.

Story 17.1 implements verified chronological fixture snapshots, training-only transforms, separately locked Isolation Forest/HBOS comparison, frozen model/report artifacts and complete anomaly-score provenance. Tests first failed on the interface scaffold, then passed against the implementation. E01/model temporal integrity: fictional January 2024 training (12 rows), February holdout (4 rows); median imputation `[15.5,26.0]`, fitted mean `[15.5,26.0]`. Changing extreme holdout values changes experiment identity while retaining identical fitted model bytes. Later-action value changes cannot change fitted scores. PyOD scores for an existing row remain identical when other holdout rows are removed.

Story 17.1 focused verification: 16 tests passed, branch-inclusive module coverage 87.31%. Baseline: 739 tests passed. Full story milestone evidence follows below.

Live HHS experiments and production promotion remain deferred: no qualified chronological feature adapter or credible independent review cohort exists. Fixture-only operation neither creates published signals nor changes case labels. Raw source paths remain configurable and no raw data is committed.

Story 17.1 milestone: 755 tests passed, 92.10% full branch-inclusive coverage. A further missing-row-set regression passed in the 17-test focused suite (86.70% module coverage); the full run collected before that extra test was added. Built wheel retains the exact optional lock. `uv pip check`: 142 compatible packages. Existing upstream warnings: Dagster telemetry and PyOD/scikit-learn estimator tags.

Story 17.2 implements fixed-budget selections, verified holdout/model lineage, independent review completeness, actionable yield/data-defect burden/minutes/subgroup coverage, threshold sensitivity, and immutable manual-decision basis. Original training/holdout manifests and resolved hyperparameters are retained in model reports. Changed review policy invalidates a prior manual decision. Missing or unreviewed outcomes leave metrics unknown; inaccessible artifacts fail visibly. Report/storage retries retain identities and do not touch cases.

Review evaluation extension: fictional fixed budget 2, four holdout observations, one selected observation per subgroup. Model selections have two actionable dispositions; disjoint rule selections have two data defects. Actual model/rule yield 1.0/0.0, model/rule data-defect fraction 0.0/1.0, 10 minutes/candidate, subgroup selected/eligible coverage 0.5 each. Explicit thresholds 0.0 and 1.0 produce capped and empty sensitivity selections; the empty scenario has unknown yield/burden. A positive recommendation remains fixture-only and cannot authorize activation.

Focused module coverage: experiments 86.70%, evaluation 85.93%, combined 86.26% before the resolved-hyperparameter regression. Full milestone evidence follows below.

GitHub run [37150980533](https://github.com/tauliang/fiscal-sentry/actions/runs/37150980533), Story 17.1 head `ebff2a6`: job `111284644269` ran zero steps. Annotation: account payments failed or spending limit needs to be increased. This is a CI infrastructure blocker, not a successful hosted test run.

Story 17.2 milestone: 785 tests passed, 91.77% full branch-inclusive coverage. The focused model suite passed 47 tests, including the extra resolved-hyperparameter regression added after full-suite collection. `uv lock --check --offline` passed; the ingestion lock is unchanged.

Final verification: **788 tests passed, 91.76% full branch-inclusive coverage**. Both model modules exceed 80%: experiments 86.70%, evaluation 85.86%; combined 86.20%. The 49-test model suite passed. Corrected built-wheel smoke verified locked fitting, baseline provenance and immutable comparison in an isolated import path. `uv pip check` passed with 142 compatible packages. No tracked raw Parquet/Arrow/Feather/CSV/TSV/DuckDB payloads were found; the main ingestion lock is unchanged.

One fresh independent gpt-6-astra reviewer found two Important defects and no Critical or Minor defects. Both were reproduced with failing regressions and corrected in one fix pass: baseline configuration changes now alter the comparison/promotion basis even if candidate IDs remain unchanged; models with more data defects than actionable reviews cannot receive a positive recommendation. Both regressions passed, followed by the full 788-test suite. No second review was dispatched and no minors were deferred.

## Rulings I made

- Ruling: Reuse the clean dedicated checkout on the requested feature branch — established session workflow and no concurrent edits — cost if wrong: move work to a separate checkout.
- Ruling: Define strict immutable JSON experiment inputs with row-set manifests and count-only feature metadata — the plan leaves concrete model input schemas unspecified — cost if wrong: version and adapt the input contract.
- Ruling: Use PyOD HBOS rather than ECOD — HBOS preserves training-fitted scoring across holdout batch changes, whereas ECOD incorporates scoring samples into its empirical distributions — cost if wrong: replace the comparison model through a new config version.
- Ruling: Gate all live execution and publication — source qualification and independent reviews are absent, and fixture results cannot authorize production — cost if wrong: live activation remains delayed until a reviewed adapter exists.
- Ruling: Add immutable fixed-budget selection and reviewed-policy adapters — the plan does not specify concrete baseline/review wire shapes — cost if wrong: version and adapt those schemas.
- Ruling: Return recommendation and a pinned manual decision record while always refusing fixture activation — synthetic reviews cannot confer production authority — cost if wrong: a future reviewed promotion adapter is needed.
- Ruling: Preserve model evidence as experimental reports without publishing candidates to cases — live prerequisites are absent and the conditional execution contract explicitly allows the blocked path — cost if wrong: add a separately qualified signal/evidence adapter before live activation.
- Final: Ruling: Live qualification, production execution, signal publication and case integration remain deferred — the conditional contract permits a fixture/blocked implementation and no source/review authority exists — cost if wrong: live use waits for qualified adapters.
- Final: Ruling: Fixture producers and externally supplied rule selections remain operator-trusted — no HTTP or live activation boundary accepts them; rule/configuration and evaluation provenance are now verified and pinned — cost if wrong: independent source authentication/recomputation is needed before broader use.
- Final: Ruling: Hard process limits and cross-platform bitwise identity remain outside fixture guarantees — admission bounds are enforced, hosting supervision is required before live execution, and changed model bytes create new identities — cost if wrong: add supervised resource enforcement and platform qualification.
- Ruling: Proceed with the already requested push and PR without a finishing menu — the user's integration choice is explicit — cost if wrong: the PR can be closed without merging.

Delivery: [PR #71](https://github.com/tauliang/fiscal-sentry/pull/71), non-draft, `feat/epic17` → `main`. Separate story commits: `ebff2a6` (#50) and `ab86678` (#51); final review corrections: `3f6cd6f`.

Final code-head hosted check [37151653480](https://github.com/tauliang/fiscal-sentry/actions/runs/37151653480), head `3f6cd6f`, job `111286609243`: zero executed steps. Exact annotation: “The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings”. Local tests passed; hosted CI remains blocked by account billing/spending settings.
