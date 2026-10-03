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
