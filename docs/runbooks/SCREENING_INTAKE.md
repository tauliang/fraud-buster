# Trusted screening intake

`fraud-scout import-screen --config /absolute/private/operator.json --receipt /absolute/private/intake.json` imports the fixed, ordered 24-record screening selection as native provider dossiers and open, unassigned, unreviewed cases. This is a local operator command. It does not publish signals, start a campaign, qualify a model, contact providers or claim independent human review.

Keep publisher data, reports, operator configuration, credentials, receipts and CAS outside the checkout. Initialize the intended isolated database/schema with the normal checksum-pinned migrations before intake. This command neither migrates nor seeds a database. Use the same dedicated operator subject, original source location, final artifact root and cohort on every retry. A previously registered dossier without a case is accepted when its case is created; an existing identical case is a duplicate. Cases are never reset during replay.

## Operator configuration

Create canonical absolute directories without symlinks. Raw, build and artifact directories must be disjoint. The database URL is read only from a separate regular file with mode `0600`; the importer never prints it. The optional `schema` is an existing isolated lowercase SQL identifier. Every connection opened by the importer sets its quoted search path; a caller injecting a test/operator connection factory must install the intended schema itself.

The JSON accepts exactly these fields; `schema` and the separately described `data_scopes` option are optional. Replace every placeholder with independently checked operator values. Expected digests, source metadata, read roots and cohort come from the operator, not from paths or authority claims inside a report.

```json
{
  "contract_version": 1,
  "settings": {
    "HHS_DATA_ROOT": "/absolute/private/raw",
    "FRAUD_SCOUT_BUILD_ROOT": "/absolute/private/build",
    "FRAUD_SCOUT_ARTIFACT_ROOT": "/absolute/private/artifacts-final",
    "FRAUD_SCOUT_AUTH_MODE": "local",
    "FRAUD_SCOUT_BIND": "127.0.0.1",
    "FRAUD_SCOUT_ANALYTICS_MEMORY_LIMIT": "256MiB",
    "FRAUD_SCOUT_SPILL_LIMIT": "256MiB"
  },
  "database_url_file": "/absolute/private/secrets/database_url",
  "schema": "screening_demo",
  "provider_source_roots": ["/absolute/private/raw"],
  "operator_subject": "hhs-screening-intake-operator",
  "report_dir": "/absolute/private/reports/frozen-screen",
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
    "path": "/absolute/private/raw/medicaid-provider-spending.parquet",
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

The source revision is `canonical_id('dataset_revision', {'dataset_id': 'medicaid-provider-spending', 'artifact_hash': original_sha256})`. `source.path` is configurable on disk and must be a direct child of one configured source root. It is the only publisher path read. The report's `source-integrity.json.path`, `source_parquet`, database paths and URLs confer no read permission. Additional report filenames may be pinned in `input_sha256` (maximum 32 regular direct-child files); they are provenance only and are not promoted into dossier facts. Unknown config fields, submitted actor/roles, unbounded scopes and inline database URLs are rejected. The fixed importer receives only an analyst role. Its default authority is the single configured HCPCS/Medicaid/billing/cohort scope.

For replay after legitimate reference evidence has been attached, the trusted operator may explicitly add `data_scopes` at the top level. It must be a list of one to three exact four-field objects. The primary HCPCS/Medicaid/billing scope is required. Only enrollment/Medicaid/provider and revoked/Medicare/provider may be added, and every object must use the configured cohort. Extra fields, duplicate scopes, unknown tuples, malformed values and different cohorts are rejected. For example:

```json
"data_scopes": [
  {"dataset": "hcpcs", "program": "Medicaid", "provider_role": "billing", "cohort": "hhs-screen-2026-12-11"},
  {"dataset": "enrollment", "program": "Medicaid", "provider_role": "provider", "cohort": "hhs-screen-2026-12-11"},
  {"dataset": "revoked", "program": "Medicare", "provider_role": "provider", "cohort": "hhs-screen-2026-12-11"}
]
```

This is an operator assertion in private configuration. Reports, current case contents and HTTP inputs never add authority. The existing whole-case authorization remains enforced on every native creation retry: with the primary-only default, replay of a case containing either additional reference scope explicitly fails with `forbidden`. Grant only the approved scopes required for the intended investigation. Configured scope changes do not alter selection, dossier, bundle or case identities and do not reset investigation history.

Use a **separate replay receipt** while verifying permissions or replay behavior, such as `--receipt /absolute/private/replay-check.json`. A failed run replaces its own destination with a failed receipt; preserving the successful health receipt keeps readiness available to an appropriately scoped reader.

## Admission and accounting

Before mutation, intake hashes all pinned report bytes and independently hashes the entire original Parquet. It checks the publisher revision, byte/row counts, source implementation, feature/rule/config identities, exactly 24 reconciled declared evaluations, and exact ordered membership in two 12-record rankings. It rejects duplicate record identities rather than silently deduplicating the selection. Whole-file, digest or enumeration failure writes a failed receipt with zero attempts.

Each record derives publisher row-group coordinates from original Parquet metadata and the extraction's physical ordinals. The extraction never establishes completeness or source authority. Native `build_provider_dossier` independently reads and hashes original cells, verifies every provider/code/nine-month locator and exact integer count, rejects duplicate grains, and recomputes R001. Registration performs full native verification again. The saved baseline/scoring dates, counts, exact median/ratios, trigger and outcome must match. All-history prior-year observations are informational and outside this native nine-month calculation, so their absence does not create a false mismatch.

Registration and unassigned case creation share one transaction per record. A failed case rolls back its registration. Already committed immutable CAS bytes can remain for retention. Case creation uses `provider-intake:<dossier_id>`, the existing principal/key advisory lock, and a dossier intake lock. A changed body conflicts; a changed operator cannot silently create a second intake case for that dossier. A changed operator also cannot adopt an existing receipt.

Every completed record atomically replaces the receipt with mode `0600`; files and the destination directory are flushed. It records input byte digests, base-HEAD `implementation_commit`, `worktree_dirty`, the executing intake module's `importer_source_sha256`, semantic selection basis and ordered per-record record/subject/window/dossier/bundle/case identities, registration status and `accepted`, `duplicate` or `failed`. Errors expose only a code and stage. The final invariant is `accepted + duplicate + failed = attempted_count = 24`. Exit `0` requires all 24 accepted/duplicate; any failure exits `2`. A failure before complete enumeration stays explicitly failed and never becomes a successful empty intake.

A process crash after database commit but before receipt replacement is safe to retry. The database's immutable creation response and stable key recover that case as a duplicate. Re-run the same command to finish or replay. Replay repeats full source admission checks and creates no new case events. The receipt's historical intake state does not constrain later claims, notes, supplements, assessments or case lifecycle changes.

Receipt `implementation_commit` identifies the checkout's base HEAD; it does not assert a clean checkout. `worktree_dirty` includes tracked and untracked changes and is `null` when Git status is unavailable. `importer_source_sha256` identifies the exact executing intake source bytes, so a working-tree acceptance can be matched to the final committed source. These fields are execution provenance only.

Record and selection identities exclude attempt IDs, timestamps, current Git HEAD and physical paths. The selection basis pins the publisher revision/digest, original implementation, feature/rule/config identities, selector SQL digests, cohort, ordered record identities and explicit ranks. Final dossier coverage contains this basis and clear evidence limits; preflight bundles are never accepted as the final input. Native source and CAS logical roots remain frozen identities. Preserve those roots across retries; physical relocation uses the existing trusted read-mount mechanism rather than editing frozen bundles.

## Readiness integration

```python
from fraud_scout.operations.screening_intake import verify_intake_receipt

metadata = verify_intake_receipt(connection, receipt_path, health_actor, settings)
```

The caller supplies the intended isolated connection, `artifact_root`, `provider_source_roots` and an authenticated server-configured reader. Its subject may differ from the importer. The helper verifies all 24 ordered outcomes, semantic selection/record identities, original principal-bound case keys, immutable creation events, registered dossiers and original/current case pins. It checks current whole-case scopes and every required native scope, plus bounded `verify_provider_dossier(full=False)` artifact integrity. It verifies historical open/unassigned/unreviewed creation while permitting legitimate subsequent workflow changes. It does not scan the original source during health checks; full verification remains at intake and material export.

Success returns only `state`, `selection_id`, `expected_count`, outcome `counts`, `case_count` and ordered `record_ids`. Missing/invalid/corrupt receipts, cases or artifacts fail explicitly with `IntegrityFailure`; insufficient current scope raises `Forbidden`. A receipt count alone never establishes readiness.

For the separately guarded real-data launcher, use `fraud-scout review-demo --config /absolute/private/demo.json` and follow [the real-data demo runbook](REAL_DATA_DEMO.md). Screening patterns remain leads; national line aggregates do not establish payer state, adjudication, service units, fraud, loss or genuine independent review.
