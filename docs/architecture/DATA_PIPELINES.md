# Fiscal Sentry data pipeline contracts

This document specifies the proposed pipeline from a published HHS artifact to a reproducible analytical snapshot. The orchestration unit is a data asset with a recorded input revision, transformation version, output manifest, checks, and status. Bulk rows stay outside the application database.

## Assets and dependencies

| Asset | Inputs | Output and grain | Gate before downstream use |
|---|---|---|---|
| `source_catalog` | Official catalog or pinned local manifest | Dataset release metadata | Known source, source window and contract version |
| `raw_artifact` | Catalog entry or existing local file | One immutable artifact revision | Size/hash verified; readable Parquet; metadata captured |
| `raw_profile` | Raw artifact | Metrics by dataset and relevant partition | Schema contract, month range, count consistency and quality populations assessed |
| `typed_source_cells` | Raw artifact, type policy | Original public source rows plus locators | Safe casting; original values retained; no unrecorded row drops |
| `identifier_validation` | Distinct source identifiers | NPI validation result by revision and identifier | Format, placeholder and check-digit categories recorded |
| `quality_annotations` | Typed cells, profile, validation | Flags by source row or compressed row set | Mutually exclusive primary exclusions and additional flags reconcile |
| `source_issue_records` | Profile and annotations | Source defect/uncertainty records | Provenance and scope included; no fraud characterization |
| `reference_snapshot` | NPPES, code files or action references | Versioned provider/code/action observations | Integrity, effective/observed dates and scope checked |
| `temporal_identity_views` | Qualified identifiers and references | Exact role-aware matches and interval results | Join cardinality preserved; ambiguity explicit |
| `analysis_eligibility` | Quality, reference availability, reviewer policy | Capability status by cohort | Available/exploratory/blocked reasons recorded |
| `feature_snapshot` | Qualified facts, interval views, eligibility | Declared provider-role/code/month grain | Denominators, temporal continuity and lineage checked |
| `relationship_edges` | Qualified NDC or HCPCS role pairs | Role-specific provider-pair/month/code aggregates | Missing roles excluded from edges but included in coverage reporting |
| `rule_results` | Features, rule/config version, eligibility | Signals plus evaluation status | Required capability available; record why any rule is blocked |
| `evidence_bundles` | Signals, source-row maps, comparisons | Immutable per-signal evidence manifest and exhibits | Recompute trigger; verify manifest references and hashes |
| `serving_snapshot` | Feature marts, signal index, bundles | Closed read-only analytical snapshot | All output checks pass; writer closed |
| `publication` | Serving snapshot, manifests and checks | Catalog activation and candidate index in PostgreSQL | Transaction commits only after artifacts exist |

Dagster coordinates these assets. dbt Core manages SQL model dependencies, contract tests and SQL transformations; Dagster runs the dbt job as one controlled build operation for each private analytical database. Native Python assets handle downloads, complex checks, evidence packaging and optional models. This avoids separate dbt subprocesses fighting over the same DuckDB file. [Dagster](https://github.com/dagster-io/dagster), [dbt-duckdb](https://github.com/duckdb/dbt-duckdb)

## Source revision contract

Every dataset revision records:

- `source_id`, `dataset_id`, publisher release label, artifact URI and format.
- Publisher checksum when provided, observed SHA-256, expected/observed byte count, verification outcome, ETag and final download URI when available.
- Retrieval timestamp, publisher publication date, source extract date, coverage start/end, and whether dates are known, approximate or absent.
- Original schema, schema-contract version, methodology artifact references and their hashes.
- Source-grain definition, units/count semantics, privacy suppression rule, known limitations and source-specific adapters used.

A canonical revision ID includes dataset identity and artifact SHA-256. A run fingerprint includes ordered input revision IDs, relevant reference revisions, transformation Git commit, configuration and policy hashes, dependency-lock hash, rule/model versions and runtime engine version. Store resolved values rather than only an environment variable name.

For local import, compare the existing file to the pinned publisher manifest, then register its verified location. The first run can reuse the existing HHS workspace’s `raw/` directory through a configurable `HHS_DATA_ROOT`; repository code should not contain a machine-specific path as its default. Do not redownload unchanged verified artifacts.

## Ingestion state and recovery

Artifact states are `discovered → downloading → downloaded → verified → contract_checked → registered`. Hash or type failures lead to `rejected`; a transient transfer error leads to `retryable_failure`. Only registered artifacts can enter curation. A run holds explicit references to registered revisions, not a mutable “latest” URL.

Downloads use staging files. A resumed request checks the received range and total length, and verifies the final whole-file checksum. A server that ignores the range request requires a clean restart or separate staging file, never appending the entire object to a partial file. A changed remote ETag invalidates the partial transfer. Failed staging files are retained temporarily for diagnosis under bounded retention.

Limit transfer concurrency and disk usage. Retries use capped exponential backoff with jitter. Authentication or schema-contract failures stop rather than retry indefinitely. The adapter maintains a durable attempt record; operator retries do not duplicate registered revisions.

## Typed source contracts

Preserve NPIs, HCPCS and NDCs as strings. Trim into separate normalized fields; retain original values. Do not convert an NPI to a numeric business key. NDC padding or mapping needs a verified interpretation because multiple packaging formats can be ambiguous. Code references must be date-appropriate where possible.

Preserve source paid amounts as originally released. Derive analytical decimal amounts with a documented rounding policy, retaining conversion failures and differences. Nonfinite values, negative adjustments, placeholders, extreme magnitudes and unresolved encounter semantics receive separate flags. A high amount is a diagnostic, not an automatic assertion that the row is invalid.

A source row locator is the artifact hash plus the zero-based physical row ordinal in that original Parquet artifact. The ingestion implementation must capture physical offsets deterministically before filtering, reordering or partitioning. Prefer an explicit row-group/within-group locator when the reader exposes it. Do not use an unordered SQL `row_number()` as evidence identity. A payload hash is additional integrity evidence but cannot distinguish identical repeated rows alone.

For curated data, maintain `source_row_id`, `dataset_revision_id`, original-grain fields, normalized values, quality-policy version, and applicable flags. Transformation lineage may use partition manifests and compact row-set Parquet files rather than a PostgreSQL row for every source cell.

## Quality policy and conservation checks

Define a primary routing reason for each row and additional overlapping flags. For every release and partition:

`input rows = retained original-grain rows + rejected structural rows`.

Within the retained rows, each analysis cohort has a reproducible selected row set and a primary exclusion ledger whose categories are mutually exclusive. Additional flags are not summed as if disjoint. Reconcile arithmetic amounts separately, allowing negative adjustments and recording amounts that cannot be cast. Keep the raw unvalidated amount sum labeled as a source diagnostic.

At minimum test: expected names/types; schema changes; source/claim windows; parseable month values; NPI format and placeholder codes; known sentinel dates; enrollment end-before-start; source suppression thresholds; count nulls; beneficiaries greater than claim lines; extreme/negative/zero amounts; duplicate public spending grain; and source/referenced row counts.

Missing reference matches remain unknown. No match is different from an explicit negative status. An aggregate query failing is not a zero-quality-issue result. Persist `not_evaluated` or `failed` at the check level and block dependent capabilities.

Rows can remain available for one capability and unavailable for another. Suggested initial capability names are `count_history`, `exact_npi_matching`, `product_analysis`, `monetary_comparison`, `historical_status_reconciliation`, and `clinical_claim_review`.

## Temporal matching

Create a separate reference-observation table and interval views. Preserve observation date, effective interval, program, enrollment scope and provenance. Never infer that a current reference value existed throughout the source claims window.

Claim-month observations represent intervals. If an action starts or ends inside a month, assign boundary ambiguity. Evaluate temporal joins against both endpoints and return coverage status rather than a Boolean guess about every line in that month. Date sentinels require an explicit source-approved rule; otherwise they make interval interpretation unknown.

Enrollment checks use status-aware `EXISTS` matching or precomputed role/month coverage. Do not join 238 million spending rows directly to every matching enrollment segment and then sum the expanded rows. Preserve original cells, and attach match counts and statuses separately. A validated enrollment in one state is not proof of eligibility for an unknown submitting state.

Medicare actions and OIG exclusions have different program scope and historical completeness. Keep action and source-snapshot dates separate. The current revoked list is an enrichment snapshot, not a complete label set for historical supervised training.

## Features and partitions

Produce monthly features from qualified cells. Sum claim lines and qualified source amounts only where the source grain and duplicate checks support aggregation. Do not sum `TOTAL_PATIENTS` or `TOTAL_UNIQUE_BENEFICIARIES` into an alleged count of distinct people across cells. Each retained row's original beneficiary count can still appear in its evidence exhibit.

Feature contracts declare subject role, code system, aggregation grain, period, cohort ID, feature version, observed/missing months, source-cell count, identifier coverage, exclusions and lineage reference. Distinguish `unknown`, `not_applicable` and a measured zero. Source suppression means generating a complete calendar with zero-filled values is unsuitable for inference.

Partition facts and feature marts by dataset revision and month. Use bounded Parquet files, avoiding per-NPI or per-code directory partitioning that creates excessive small files. Compute provider relationships as SQL edge tables; load only selected neighborhoods into NetworkX. Prepare lookup marts so a provider request does not repeatedly scan every source file.

Reference changes invalidate only dependent matches, features and rules. Corrections to one historical claim month can invalidate later rolling windows and any fitted model using that period; record this dependency explicitly. Models trained on the affected observations must be versioned and reevaluated.

## Publication and idempotency

A pipeline run builds under its unique run ID. Checks verify manifests, expected partitions, reconciliations, evidence availability and queryable snapshots. Close all analytics writers, mark output manifests complete, then atomically activate catalog and serving records in PostgreSQL. Readers resolve a snapshot once per operation. Failure before commit leaves the previous snapshot active.

At-least-once execution is acceptable with deterministic identities: an existing input fingerprint can reuse completed artifacts; a signal has a deterministic identity; repeated publication upserts immutable signal rows and does not add duplicate review cases. A case is created by an analyst or explicit case-grouping policy, not each time a run retries. Review decisions live independently of recomputed analytics and are never overwritten by a detector.

New releases create new signal instances and may link them to a stable lead family. Preserve old signal/evidence references in existing cases. Case review cannot silently switch to the latest source snapshot.

A failed run records its stage and reason. Pipeline errors and insufficient prerequisites are distinct states. A rule blocked by unreliable monetary semantics is not a pipeline failure and is not a clean scan. Both states remain visible to analysts.

## Refresh and backfill policy

The proposed operator-enabled cadence is weekly catalog discovery, release-driven ingestion, and reference refresh according to the publisher's schedule. No background schedule is created by this design document. Avoid synthetic monthly claims arrivals when the source provides whole historical releases.

For a backfill: select explicit source and reference revisions; declare affected month/cohort partitions; preview downstream invalidation; run into a private output root; verify boundaries and reconciliation; compare with the prior snapshot; publish as a new version. Observed-reference information from 2026 must be labeled accordingly during a 2018 backfill. A “what was known then” evaluation needs historical references that actually existed then.

## Acceptance fixtures and failure tests

| Fixture or failure | Expected result |
|---|---|
| Corrupt file or incorrect final byte range | Artifact rejected; no downstream curation |
| Same publisher release label with different content hash | New revision retained; old revision still addressable |
| Unexpected renamed/dropped column | Contract failure; operator review before normalization |
| All-eight NDC with enormous amount | Source issue; blocked product/amount analysis as applicable; original retained |
| Valid counts but unreliable amount semantics | Count capability can remain available; monetary capability blocked |
| Blank NPI and invalid check digit | Unknown/unusable identity; no inferred named provider |
| Repeated enrollment visible fields | Preserve source rows; avoid multiplying spending |
| Action starts midmonth or follows 2024 | Boundary or later-action status; no retrospective guilt label |
| Missing month in growth baseline | Not evaluable under a consecutive-month rule |
| Retry after artifacts written but before publication | Idempotent publication; no duplicate signals or cases |
| Crash halfway through catalog transaction | Prior active snapshot remains consistent |
| New build while analysts read old snapshot | Old requests finish against their original immutable version |
| Two analysts update the same case version | One update succeeds; conflict requires refresh rather than losing a decision |
| Restore from backup | Original case evidence and source revisions can be opened |

CI uses small deterministic synthetic fixtures and dbt contract tests. A separate release qualification job runs full-data checks and resource benchmarks. Record computed results and baseline hashes; do not put the original multi-gigabyte data into GitHub CI artifacts or Git.
