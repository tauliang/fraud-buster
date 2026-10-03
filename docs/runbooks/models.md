# Chronological model experiments

This module runs fictional, bounded experiments locally. Live HHS feature qualification, independent analyst/program-integrity reviews and promotion authority remain unavailable. Nothing publishes a signal, changes a case label, estimates fraud probability or activates a production model.

Install the optional environment after the ordinary project dependencies:

```sh
uv sync --locked
uv pip install --require-hashes -r requirements/models.lock
uv run --locked --no-sync python -m pytest tests/unit/models -v
```

The optional lock is separate from ingestion. `fit_and_score` checks installed transitive package versions against it; the lock is included in built wheels. PyOD 2.0.5 HBOS with scikit-learn 1.7.2 emits an upstream estimator-tag deprecation warning; this tested lock is fixed, and upgrading it requires new qualification. HBOS uses training-fitted histograms; ECOD was avoided because scoring incorporates holdout samples into its empirical distributions. See [PyOD's ECOD implementation](https://pyod.readthedocs.io/en/latest/_modules/pyod/models/ecod.html) and [Isolation Forest's scoring contract](https://scikit-learn.org/1.5/modules/generated/sklearn.ensemble.IsolationForest.html).

Supply `training` and `holdout` as `{snapshot_id, artifact}`; snapshot ID is the SHA-256 of the immutable JSON feature payload. Version 1 payloads contain activation (`fixture` or `live`), explicit qualification, existing `Scope`, feature schema and rows. Every row contains a unique observation ID, exact service-month date, subgroup, schema-matching values and a complete source-row-set artifact reference. Schema entries specify name, float64 type and count/later_action/review_outcome kind. Only selected count features enter fitting. These are operator-provided fixture boundaries, not a source-qualification service. Later actions/reviews cannot be selected. Training must strictly precede every holdout observation, with disjoint IDs and identical scope/schema.

Configure engine (`isolation_forest` or `pyod_hbos`), seed, estimator count, feature order, transform commit, policy hash, existing absolute artifact root and total row cap (at most 10,000). Only the output path is omitted from semantic config hashing. Missing columns, order drift, scope changes, unbounded/nonfinite values, entirely missing fitted features, absent/corrupt row sets and excessive inputs fail visibly. Missing qualification or live activation returns blocked with unknown scores, never a clean zero.

Median imputation and standard scaling fit only training. Larger scores mean greater anomaly; standardized deviations explain unusual features relative to that fitted cohort and are descriptive, not causal. The model/transform pickle is a hashed output, never loaded by these interfaces. Never unpickle an untrusted artifact. Model snapshot/config/lock hashes, split boundaries, fitted state and complete holdout scores are frozen into a separate JSON report. Original input JSON pins feature and contributing-row references. Repeat execution deduplicates storage by hash and produces identical identities under the same locked runtime. Cross-platform bitwise identity is not asserted; a changed model hash produces a different experiment identity.

Inputs and generated model artifacts belong in configured disk directories, outside Git. The existing `HHS_DATA_ROOT` remains the raw-data setting. No public source files, learned artifacts or case notes belong in commits. IO failures propagate; an unreferenced completed object from a later failed report is harmless and does not establish experiment completion. Per-artifact limits are 16 MiB, feature magnitudes 1e12, at most 32 columns, at most 256 trees and one numeric thread. These are fixture admission bounds, not an OS memory/time guarantee; a hosting supervisor must impose hard process limits before any live execution.
