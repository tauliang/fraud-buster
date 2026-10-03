# Epic 17 implementation evidence

Base: `77bf811eea99791e3a67bbb7015682431be75338` from `origin/main`, including merged Epic 16 PR #70. Branch: `feat/epic17`. Stories: #50 and #51; parent #49.

Story 17.1 implements verified chronological fixture snapshots, training-only transforms, separately locked Isolation Forest/HBOS comparison, frozen model/report artifacts and complete anomaly-score provenance. Tests first failed on the interface scaffold, then passed against the implementation. E01/model temporal integrity: fictional January 2024 training (12 rows), February holdout (4 rows); median imputation `[15.5,26.0]`, fitted mean `[15.5,26.0]`. Changing extreme holdout values changes experiment identity while retaining identical fitted model bytes. Later-action value changes cannot change fitted scores. PyOD scores for an existing row remain identical when other holdout rows are removed.

Story 17.1 focused verification: 16 tests passed, branch-inclusive module coverage 87.31%. Baseline: 739 tests passed. Full story milestone evidence follows below.

Live HHS experiments and production promotion remain deferred: no qualified chronological feature adapter or credible independent review cohort exists. Fixture-only operation neither creates published signals nor changes case labels. Raw source paths remain configurable and no raw data is committed.

Story 17.1 milestone: 755 tests passed, 92.10% full branch-inclusive coverage. A further missing-row-set regression passed in the 17-test focused suite (86.70% module coverage); the full run collected before that extra test was added. Built wheel retains the exact optional lock. `uv pip check`: 142 compatible packages. Existing upstream warnings: Dagster telemetry and PyOD/scikit-learn estimator tags.
