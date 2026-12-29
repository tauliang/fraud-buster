# Trusted screening intake

The local `import-screen` command turns a fixed, ordered selection of 24 records
into provider dossiers and unassigned cases. Each begins open and unreviewed.
The command cannot publish signals, launch a campaign, qualify a model, contact
providers or certify independent human review.

## Operator configuration

Prepare the original publisher Parquet, the seven frozen inputs listed below
and independently checked selection metadata. Keep these files, configuration,
credentials, receipts and artifacts outside the checkout. Use canonical absolute
paths without symlinks and disjoint raw, build and artifact directories.
The database URI belongs in a separate file with mode `0600`.

Save this template as `/private/operator/intake.json`. Replace the example
directory, source filename, **byte and row counts**, digests and identifiers
with trusted values. Match the database, precreated `screening_demo` schema,
roots and cohort in [review-demo.json](REAL_DATA_DEMO.md#operator-configuration).
Follow [the build and migration steps](REAL_DATA_DEMO.md#prepare-and-launch)
before importing. The importer pins the selected schema on every connection
and performs no migrations or seeding.

```json
{
  "contract_version": 1,
  "settings": {
    "HHS_DATA_ROOT": "/private/operator/raw",
    "FRAUD_BUSTER_BUILD_ROOT": "/private/operator/build",
    "FRAUD_BUSTER_ARTIFACT_ROOT": "/private/operator/artifacts",
    "FRAUD_BUSTER_AUTH_MODE": "local",
    "FRAUD_BUSTER_BIND": "127.0.0.1",
    "FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT": "256MiB",
    "FRAUD_BUSTER_SPILL_LIMIT": "256MiB"
  },
  "database_url_file": "/private/operator/secrets/database_url",
  "schema": "screening_demo",
  "provider_source_roots": ["/private/operator/raw"],
  "operator_subject": "hhs-screening-intake-operator",
  "report_dir": "/private/operator/reports/frozen-screen",
  "input_sha256": {
    "verified-screen.json": "<64 lowercase hex>",
    "source-integrity.json": "<64 lowercase hex>",
    "initial_candidates.json": "<64 lowercase hex>",
    "relative_growth.sql": "<64 lowercase hex>",
    "high_volume_growth.sql": "<64 lowercase hex>",
    "source-cells.parquet": "<64 lowercase hex>",
    "verify_screen.py": "<64 lowercase hex>"
  },
  "source": {
    "path": "/private/operator/raw/medicaid-provider-spending.parquet",
    "sha256": "<independently pinned original source SHA-256>",
    "bytes": 123456,
    "revision_id": "<canonical dataset_revision ID>",
    "population_rows": 1234
  },
  "source_commit": "<40 lowercase hex source implementation commit>",
  "feature_manifest_id": "<64 lowercase hex>",
  "rule_hash": "<64 lowercase hex>",
  "config_hash": "<64 lowercase hex>",
  "cohort": "hhs-screen-2026-12-11",
  "expected_count": 24
}
```

Compute `source.revision_id` using
`canonical_id('dataset_revision', {'dataset_id': 'medicaid-provider-spending', 'artifact_hash': original_sha256})`.
The importer reads the publisher file only at `source.path`, which must sit
directly under a configured source root. Paths and URLs within reports confer
no permission. The `input_sha256` inventory accepts up to 32 regular files
directly under `report_dir`. Additional files supply provenance only.

The importer runs as an analyst. It rejects unknown fields, submitted roles,
unbounded scopes and inline database URLs. The primary HCPCS/Medicaid/billing
scope is the default. When cases carry additional reference evidence, merge
the following `data_scopes` field into both configurations. Keep the primary
scope and only the approved additional scopes. The loader
rejects extra fields, duplicates, unsupported combinations and mixed cohorts.

```json
{
  "data_scopes": [
    {"dataset": "hcpcs", "program": "Medicaid", "provider_role": "billing", "cohort": "hhs-screen-2026-12-11"},
    {"dataset": "enrollment", "program": "Medicaid", "provider_role": "provider", "cohort": "hhs-screen-2026-12-11"},
    {"dataset": "revoked", "program": "Medicare", "provider_role": "provider", "cohort": "hhs-screen-2026-12-11"}
  ]
}
```

Reports, cases and HTTP inputs cannot grant access. Replay checks access to the
whole case. For example, a case with enrollment evidence returns `forbidden`
on a primary-only replay. Adjusting authorized scopes preserves selection,
dossier, bundle and case identities and the investigation history.

## Run and replay

From the checkout root, use the same private directory as the demo. Run the
first import only once. Skip it if you already completed the intake step in
the [demo walkthrough](REAL_DATA_DEMO.md#prepare-and-launch).

```sh
export BUSTER_DEMO_DIR=/private/operator
.venv/bin/fraud-buster import-screen --config "$BUSTER_DEMO_DIR/intake.json" --receipt "$BUSTER_DEMO_DIR/intake-receipt.json"
```

On a fresh schema expect 24 accepted cases. On a retry keep the operator
subject, source location, artifact root and cohort fixed. An existing identical
case counts as a duplicate. A registered dossier with no case counts as
accepted when the importer creates its case.

Use a **separate replay receipt** to check a successful intake or test changed
permissions. A failed run replaces its destination with a failed receipt.
Overwriting the original would break demo readiness.

```sh
.venv/bin/fraud-buster import-screen --config "$BUSTER_DEMO_DIR/intake.json" --receipt "$BUSTER_DEMO_DIR/replay-check.json"
```

An unchanged replay of a completed intake should report 24 duplicates, zero
accepted and zero failed. The original receipt remains valid and no new case
events are created.

## Admission and accounting

Before mutation, intake hashes all pinned report bytes and independently hashes the entire original Parquet. It checks the publisher revision, byte/row counts, source implementation, feature/rule/config identities, exactly 24 reconciled declared evaluations, and exact ordered membership in two 12-record rankings. It rejects duplicate record identities rather than silently deduplicating the selection. Whole-file, digest or enumeration failure writes a failed receipt with zero attempts.

Each record derives publisher row-group coordinates from original Parquet metadata and the extraction's physical ordinals. The extraction never establishes completeness or source authority. Native `build_provider_dossier` independently reads and hashes original cells, verifies every provider/code/nine-month locator and exact integer count, rejects duplicate grains, and recomputes R001. Registration performs full native verification again. The saved baseline/scoring dates, counts, exact median/ratios, trigger and outcome must match. All-history prior-year observations are informational and outside this native nine-month calculation, so their absence does not create a false mismatch.

Registration and unassigned case creation share one transaction per record. A failed case rolls back its registration. Already committed immutable CAS bytes can remain for retention. Case creation uses `provider-intake:<dossier_id>`, the existing principal/key advisory lock, and a dossier intake lock. A changed body conflicts; a changed operator cannot silently create a second intake case for that dossier. A changed operator also cannot adopt an existing receipt.

Every completed record atomically replaces the receipt with mode `0600`; files and the destination directory are flushed. It records input byte digests, base-HEAD `implementation_commit`, `worktree_dirty`, the executing intake module's `importer_source_sha256`, semantic selection basis and ordered per-record record/subject/window/dossier/bundle/case identities, registration status and `accepted`, `duplicate` or `failed`. Errors expose only a code and stage. The final invariant is `accepted + duplicate + failed = attempted_count = 24`. Exit `0` requires all 24 accepted/duplicate; any failure exits `2`. A failure before complete enumeration stays explicitly failed and never becomes a successful empty intake.

A process crash after database commit but before receipt replacement is safe to retry. The database's immutable creation response and stable key recover that case as a duplicate. Resume an interrupted first import at its original destination. Use the separate replay receipt after success. Replay repeats full source admission checks and creates no new case events. The receipt's historical intake state does not constrain later claims, notes, supplements, assessments or case lifecycle changes.

Receipt `implementation_commit` identifies the checkout's base HEAD; it does not assert a clean checkout. `worktree_dirty` includes tracked and untracked changes and is `null` when Git status is unavailable. `importer_source_sha256` identifies the exact executing intake source bytes, so a working-tree acceptance can be matched to the final committed source. These fields are execution provenance only.

Record and selection identities exclude attempt IDs, timestamps, current Git HEAD and physical paths. The selection basis pins the publisher revision/digest, original implementation, feature/rule/config identities, selector SQL digests, cohort, ordered record identities and explicit ranks. Final dossier coverage contains this basis and clear evidence limits; preflight bundles are never accepted as the final input. Native source and CAS logical roots remain frozen identities. Preserve those roots across retries; physical relocation uses the existing trusted read-mount mechanism rather than editing frozen bundles.

## Readiness integration

```python
from fraud_buster.operations.screening_intake import verify_intake_receipt

metadata = verify_intake_receipt(connection, receipt_path, health_actor, settings)
```

The caller supplies the intended isolated connection, `artifact_root`, `provider_source_roots` and an authenticated server-configured reader. Its subject may differ from the importer. The helper verifies all 24 ordered outcomes, semantic selection/record identities, original principal-bound case keys, immutable creation events, registered dossiers and original/current case pins. It checks current whole-case scopes and every required native scope, plus bounded `verify_provider_dossier(full=False)` artifact integrity. It verifies historical open/unassigned/unreviewed creation while permitting legitimate subsequent workflow changes. It does not scan the original source during health checks; full verification remains at intake and material export.

Success returns only `state`, `selection_id`, `expected_count`, outcome `counts`, `case_count` and ordered `record_ids`. Missing/invalid/corrupt receipts, cases or artifacts fail explicitly with `IntegrityFailure`; insufficient current scope raises `Forbidden`. A receipt count alone never establishes readiness.

Start the [real-data demo](REAL_DATA_DEMO.md#prepare-and-launch) with
`.venv/bin/fraud-buster review-demo --config "$BUSTER_DEMO_DIR/review-demo.json"`.
These national service-month aggregates support screening. Payer state,
adjudication, service units, fraud and loss require other evidence.
