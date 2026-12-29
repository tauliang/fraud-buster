# Data model and lineage

## Identity and canonicalization

Use UUIDs for operational entities such as runs, cases and events. Use SHA-256 content identities for immutable inputs, configurations, snapshots and signals. The canonical hash envelope is UTF-8 JSON with lexically sorted object keys, compact separators, no NaN/Infinity, ISO dates, UTC timestamps, decimal strings and explicit nulls. Ordered collections retain order; collections defined as sets are sorted before encoding. Include a type tag and contract version in each envelope to prevent cross-type collisions.

| Identity | Canonical inputs |
|---|---|
| Dataset revision | Dataset ID and whole-artifact SHA-256 |
| Physical source row | Dataset revision, zero-based row group, zero-based row within group |
| Input fingerprint | Sorted revision set, references, transform commit, policies, configuration, rules, model and dependency-lock hashes |
| Feature key | Snapshot, provider role/NPI, code system/code, month, cohort and feature contract |
| Signal ID | Rule/config version, feature snapshot, subject role/NPI, cohort, code, observation interval |
| Lead-family ID | Rule family, subject role/NPI, program, code/cohort definition; excludes release and rule threshold version |

Retain a global physical ordinal for convenient extraction, but row-group/within-group coordinates are authoritative. Identical source payloads have distinct row identities. Payload hashes verify content and never replace physical identity. Capture locators from deterministic Parquet batches before filters or SQL reorderings.

## Analytical records

Bulk facts and lineage maps live in Parquet, with queryable immutable DuckDB snapshots. Store original source values alongside normalized values or reference a recoverable original artifact. A revision's adapter manifest maps original column names to the following logical fields; missing required mappings block the adapter instead of substituting an invented source field.

Iteration 01 manifest validation returns a detached, validated JSON dictionary at the declared interface. This prevents caller-owned input mutations from changing the validated result. Durable artifact immutability is enforced by later storage and publication modules; a mutable validation result is not itself published evidence.

| Record | Grain | Logical fields |
|---|---|---|
| HCPCS cell | One original source row | Source locator, billing/servicing raw and normalized NPIs, HCPCS, service month, source amount, decimal diagnostic amount, released line/beneficiary counts, flags |
| NDC cell | One original source row | Source locator, billing/prescribing raw and normalized NPIs, raw NDC, product interpretation status, service month, amount/count fields, flags |
| Enrollment segment | One original enrollment row | NPI, state, raw status/type/plan, raw start/end, interpreted half-open interval, interpretation policy and flags |
| Program action | One original action row | NPI, enrollment ID, program, raw action dates, interpreted interval when supported, extract/release/observation dates, history completeness |
| Provider observation | NPI and reference revision | Names/entity attributes, reference observation date, supported effective dates and attribute provenance |
| Monthly feature | Provider role, code, month, cohort and snapshot | Released line count, contributing cell count, coverage, qualification state, optional qualified amount and row-set reference |
| Relationship edge | Dataset, role pair, two usable NPIs, code, month and snapshot | Released line count, cell count, denominator scope, role/product coverage and row-set reference |

Identifiers are strings. Normalization trims whitespace but does not silently repair check digits or pad ambiguous NDC representations. An NPI is `missing`, `malformed`, `placeholder`, `check_digit_failed`, or `structurally_valid`. Registry resolution is a separate field; a valid check digit does not establish a known provider.

Iteration 04 exposes `source_revision_id`, `row_group`, `row_in_group`, `physical_ordinal` and `source_row_id` as reserved Arrow fields. The reader requires an already verified read-only revision and preserves original fields and schema metadata. Normalization takes mapped logical fields and an explicit versioned policy; typed output retains every original publisher column alongside declared normalized types. The metadata pins the adapter, policy and transform version. Unsupported enrollment interpretation remains unknown unless an explicit policy supports inclusive-end conversion and, separately, absent open ends. Code interpretation and registry lookup remain unresolved at this stage.

Money normalization uses finite original values, conversion from the preserved finite value’s shortest round-trip decimal representation and rounding to cents with ties away from zero. Use `DECIMAL(38,2)` for cell arithmetic and aggregates, with overflow checks. Preserve the original binary floating value and comparison differences. This is the proposed detailed normalization policy; reproduce the earlier workspace’s original diagnostic sums under its recorded policy separately rather than claiming bit-for-bit equivalence across policies. Monetary API fields are decimal strings and include metric class, currency assumption and policy ID. A value cast failure is null with a reason, never zero.

Enrollment intervals use `[start, end_exclusive)` only when source methodology supports the conversion. Preserve raw inclusive end dates; convert by adding one calendar day with overflow handling. An absent end can mean open-ended only under an explicit source interpretation. Sentinel or unsupported dates remain uninterpretable. Monthly activity uses `[first_day, first_day_next_month)`.

Do not deduplicate repeated visible enrollment fields. Do not sum beneficiary counts across cells into distinct people. Do not combine HCPCS and NDC expenditure populations.

## PostgreSQL operational schema

The following is a logical schema; physical migrations must encode these constraints. Use `timestamptz` for audit times and text enums guarded by checks or reference tables. Store compact JSONB contracts, never the full source-cell corpus.

| Table | Key fields and relationships | Required constraint/index |
|---|---|---|
| `dataset_revision` | revision_id, dataset_id, artifact_hash, release_label, schema_hash, integrity_state, manifest_uri | Unique(dataset_id, artifact_hash); verified hash required before registration |
| `artifact` | artifact_id, content_hash, URI, bytes, format, completion_state | Content/URI immutable after complete; referenced objects must be readable |
| `pipeline_run` | run_id, fingerprint, attempt, resolved_inputs, stage, status, timestamps, error_code | Unique(fingerprint, attempt); index(status, requested_at) |
| `analysis_request` | request_id, requester, idempotency_scope/key, body_hash, run_id | Unique(scope, key); immutable request body after acceptance |
| `outbox` | event_id, request_id, type, payload, lease_until, delivery_attempts | Unique(request_id, type); index on undelivered records |
| `snapshot` | snapshot_id, fingerprint, manifest_hash, artifact_id, state | One immutable ready record per completed fingerprint |
| `snapshot_channel` | channel_name, snapshot_id, generation | Primary key channel_name; compare-and-swap generation for activation |
| `quality_result` | snapshot/revision, check_version, scope_hash, result, metrics, rowset_uri | Unique(scope_hash, check_version, input revision); index(result) |
| `capability_result` | snapshot, cohort_hash, capability, status, policy_hash, reasons | Unique(snapshot, cohort_hash, capability, policy_hash) |
| `rule_evaluation` | run, rule/config, cohort, counts by outcome, result manifest | Unique(run, rule/config, cohort); conserved evaluation populations |
| `signal` | signal_id, snapshot_id, family_id, subject, trigger, evidence_bundle_id | Unique signal_id; indexes(snapshot, rule, priority, signal_id), (subject_npi, role) |
| `evidence_bundle` | bundle_id, manifest_hash, artifact_id, source snapshot | Complete/hash-verified before any published signal reference |
| `review_case` | case_id, state, disposition, assignee, version, approval_basis_hash | Index(state, assignee, updated_at); version >= 1 |
| `case_signal` | case_id, signal_id, attached_at, actor | Unique(case_id, signal_id); signal immutable |
| `review_event` | event_id, case_id, sequence, actor, type, before/after version, reason, evidence refs | Unique(case_id, sequence); application role cannot update/delete |
| `review_approval` | approval_id, case_id, reviewer, case_version, basis_hash | Reviewer distinct from submitting analyst; approval invalidated by basis change |
| `export_job` | job_id, case_id, pinned_version, evidence manifest, state, artifact_id | Immutable export basis; authorization checked again at download |

Use foreign keys for operational references. Reject dangling evidence and case-signal links. Cascading deletion is unsuitable for published provenance; retire records and retain history. A retention job must prove that no cases, exports, snapshots or legal/administrative holds reference an artifact before removal.

Iteration 02 stores the initial revision provenance immutably and appends later labels, source dates, mapping versions and scope observations to `revision_observation`. Registration requires a caller attestation of verified whole-artifact integrity and matching observed/expected bytes when the expected size is known. Unknown expected size stays null. Source transfer and hashing enforce that attestation in iteration 03. Operational records can be registered only against a matching complete artifact; ready snapshots reference complete artifacts.

## Lineage and eligibility

A row-set artifact contains sorted unique physical locators, dataset revision and extraction-policy version. Feature lineage maps each feature key to input row sets and the aggregation expression hash. Evidence references complete row sets plus bounded extracts; UI preview truncation does not truncate reproducibility.

Eligibility is capability-specific: `available`, `exploratory`, or `blocked`. Subject/window evaluations can additionally be `not_evaluable`. Store numerator/denominator definitions, exclusion reasons and policy evidence. A user cannot turn a blocked capability on by changing a dashboard filter; a reviewed policy revision and new analysis are required.

## Evolution

Adapters accept known additive columns without using them until a reviewed mapping exists; missing/renamed required fields block. Analytical schema changes create versioned outputs. Operational migrations use additive fields first, backfill, then require constraints; incompatible API changes require a new API version. Historical bundles retain their original contract and render through version-aware readers.

## Iteration 12 interpreted reference contract

`interpret_reference(kind, located_logical_row, metadata, policy)` preserves original fields, the canonical physical locator, program/state/cohort, separate observed/release/extract dates, exact semantic category and uninterpretable flags. Versioned policy review is supplied by trusted pipeline configuration, never an HTTP claim. Enrollment and action normalization policies are independent; choosing inclusive enrollment ends does not qualify action intervals. The checked-in live policy is blocked, while the fictional acceptance policy cannot interpret a live cohort.

`match_month(subject, month, references, policy)` returns a sealed one-subject/month match with `source_cell_multiplier=1`, temporal/program/history outcomes, matched locators, later context, all relevant dated exhibits and coverage. Contradiction requires intersecting active/inactive intervals in the same known reference program/state. Missing activity state retains state-specific context without establishing payable status. The complete reference input population is bounded by policy; exceeding the limit rejects the operation rather than returning a partial clean result.

### R002 supplemental exhibits

Iteration 12 registers immutable `status_context` exhibits against an existing ready activity snapshot. It validates registered reference source provenance, independently replays the original Parquet populations, and pins even empty source revisions. The contextual namespace is separate from R001 growth signal and case bundle contracts. Case attachments continue to read their original pinned bundles; R002 timeline context is explicitly supplemental. Four-dimensional authorization covers both activity and reference scopes. Missing policies or history remain blocked or not evaluable, with null counts, and no payment-loss interpretation.

## Iteration 16 conditional monetary contract

A trusted operator supplies `qualify_monetary_policy(policy, evidence)` with a single dataset/program/provider-role/revision/cohort scope. A versioned policy names one exact code, payment interpretation, currency, units, payer, state and service context. Signed negative adjustments are retained; original amounts and exclusions remain addressable. Extreme trimming alone never qualifies payment meaning. Missing meaning/context/denominator or unreadable/expired/mismatched approval evidence returns `blocked`, not a measured zero. Reviewer authority is established by trusted operator configuration, never by analyst request fields.

The first executable comparison is **approved-unit-rate-v1**: for each selected original cell, independently documented comparable units times an explicit approved unit rate yields a benchmark amount, rounded to cents with ties away from zero. The source amount and signed benchmark difference are separate fields; neither is confirmed improper payment. An `exposure_only` policy leaves the benchmark and difference null. There is no default peer population, rate or threshold. The synthetic contract fixture uses fictional units, payer/state/context and a fictional rate of USD 2 per unit solely to prove calculation behavior; it is not a recommended live rate or detector threshold. Live HHS payment meaning and denominators remain unqualified.

The content-addressed approval JSON pins the exact policy hash, root scope, interpretation-methodology artifact hash, optional rate-evidence artifact hash, reviewer/authority, activation class and validity interval. Both supporting artifacts must be available. Qualification recomputes these bindings at a supplied aware run timestamp. Monetary features replay the complete bounded quality ledger, reverify immutable facts and approval, and match RunContext inputs/policies/revisions before publication. Evidence exports retain policy and approval, original row locators and values, normalization differences, exclusions, snapshot and resource/runtime versions. Retry identities exclude attempt/run UUIDs. Existing count signals and case evidence are unchanged; live monetary publication into those namespaces requires later separately reviewed integration.

Monetary v1 decimal inputs are bounded software representations: rates and comparable units are positive and less than 10^36; encoded strings have at most 4096 characters and decimal exponents no smaller than -1024. Unsupported unit precision is a named blocked outcome, and unsupported rate contracts are rejected before approval. Products use operand-derived precision before the single cent-rounding step; tiny accepted values cannot cross a cent boundary through intermediate rounding. Decimal totals and each provider/code/month group are checked independently for DECIMAL(38,2) overflow.

The local builder checks its cooperative deadline after cohort replay, during row/group calculations, around serialization and storage commits, and before returning completion. `spill_mb` caps cumulative private JSON staging bytes before writing. Blocking filesystem operations require a hosting job deadline for immediate interruption. Arrow batch-size checks reserve part of the memory budget, but Python/ledger/grouping/serialization memory is a heuristic rather than a qualified process-memory ceiling; live full-source capacity is not established by these bounded fixtures.

## Iteration 18 conditional linkage boundary (version 1)

Dated observation JSON is pinned to a complete evidence artifact, source revision and existing four-dimensional authorization scope. Raw NPIs and attributes remain immutable. Exact usable-NPI groups retain all observation dates and distinguish structural validity from registry confirmation. Shared addresses, changed names and contradictory identifiers are separate uncertainty context. Observations after the supplied as-of date, mismatched scope/activation, duplicate IDs and excessive populations fail. Probabilistic candidate generation remains blocked until verified dated enrichment and reviewed linkage policy exist; null candidates are never reported as a measured zero. See the [linkage runbook](../runbooks/linkage.md).

Human link proposals are registered only by a scoped trusted operator and remain distinct from source observations. A proposal pins two dated evidence-backed records, a root authorization scope, policy/configuration and dependency graph. Live proposals remain blocked. The PostgreSQL review tables store immutable proposals, decisions, identity-view versions and invalidation plans, with a mutable version-checked head. A scoped authenticated reviewer records accept/reject, reason, evidence and expected view version; idempotent retries cannot replace an earlier decision. Contradictory usable exact IDs cannot be accepted. Identity views reference observation pairs and never fill missing source NPIs. One transaction commits event/version/invalidation/head or none. Retention scans include the new references; backup inventory discovers their nested manifests.

Iteration 14's bounded dependency graph now also plans reference invalidation from old/new identity-view hashes. Required per-asset base fingerprints bind ordinary source/configuration inputs, and the head has a composite foreign key to its exact version/hash. Declared reference consumers and descendants receive new fingerprints and rebuild requirements; source-only facts and pinned historical cases remain unchanged. Invalidations are durable private plans, not snapshot activation or automatic case edits. New analytics must consume the new view hash and pass ordinary verification/publication. This fixture boundary does not authenticate enrichment authorities or infer probabilistic matches.
