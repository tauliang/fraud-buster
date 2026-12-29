# Pipeline execution and publication

## Asset interface

Each Dagster asset accepts a resolved input manifest and emits an output manifest plus checks. The manifest contains asset name/version, run ID, input identities, policy/config hashes, output URIs/hashes/bytes/row counts, partition bounds, check outcomes, engine/lock versions, start/end times and completion state. Outputs under construction are invisible to readers.

Use one active analytical build in the initial pilot. A build owns its private DuckDB database; dbt runs sequentially inside that build. Downloader and evidence extraction tasks may run concurrently within their own bounded resources. Cross-build artifacts can be reused only by matching content identity and verification, not by filename.

```mermaid
sequenceDiagram
    participant A as Analyst API
    participant P as PostgreSQL
    participant D as Outbox dispatcher
    participant G as Dagster
    participant W as Build worker
    participant S as Artifact storage
    A->>P: Request + idempotency record + outbox in transaction
    A-->>A: Return request ID and HTTP 202
    D->>P: Lease pending outbox item
    D->>G: Submit with deterministic run key
    G-->>D: Durable submission acknowledgment
    D->>P: Mark submission delivered
    G->>W: Execute resolved assets
    W->>S: Write private artifacts and evidence
    W->>S: Close writers and verify hashes
    W->>P: Register ready snapshot and signals atomically
    W->>P: Optionally activate channel with generation check
```

Submission acknowledgment records dispatch, not successful execution. Worker callbacks or reconciler polling update execution state independently. A lost acknowledgment causes resubmission with the same run key and attachment to the existing execution.

## Stages and error handling

| Stage | Success criterion | Failure behavior |
|---|---|---|
| Discover/import | Official source plus pinned revision metadata | Unknown source is rejected; no automatic arbitrary-URL fetch |
| Transfer | Whole object in staging, bounded size | Retry transient network/5xx up to five attempts; honor bounded Retry-After for 429; permanent 4xx stop |
| Integrity | Byte count/hash agree with manifest | Reject corrupt staging; never register a partial artifact |
| Contract | Required column mappings and readable types | Block schema drift pending adapter revision |
| Normalize/profile | Physical row identity retained; conservation verified | Failed casts routed explicitly; fatal structural error blocks dependent assets |
| Qualify/match | Capability-specific population and role/date matches | Missing inputs block capability; do not fail unrelated count analysis |
| Build features | Declared grain and denominators verified | Duplicate-grain ambiguity blocks aggregation of affected cohort |
| Evaluate | Every scheduled subject/window has an outcome | Rule failure recorded independently of blocked prerequisites |
| Package evidence | Trigger recomputed and row-set/files verified | Signal cannot publish without complete evidence |
| Publish | Catalog transaction committed after artifact completion | Old active snapshot survives failure; orphan artifacts can be reconciled |

Transfer backoff starts at two seconds, doubles with jitter and caps at sixty seconds. These are initial configurable operational values. Range resumes require matching remote identity and correct Content-Range. If identity/ranges cannot be verified, restart into a new staging file. Apply an overall attempt timeout and size ceiling from the source contract.

Iteration 03 pins local source schema/mapping contracts and verifies raw files in place, publishing only compact import receipts. Raw mounts remain read-only and must be retained while referenced. Transfer identity includes pinned source metadata, bounds and allowed hosts. Its five-attempt budget persists across process resumes; a terminal failure requires an explicit reviewed reset operation or changed input/configuration before new work. Verified closed staging is rehashed before cache/recovery reuse, and failed storage or transfer work cannot appear as a registered revision.

The per-attempt deadline includes connection establishment, response headers and streamed body reads. Header receipt uses a bounded worker and socket shutdown on expiry, so slow header traffic cannot extend the attempt. An already-running resolver may finish in the background; cancellation prevents that worker from issuing a subsequent request.

## Source adapter and quality flow

Read deterministic row-group batches and assign locators before transformation. Map exact source names from a versioned adapter contract. Trim identifier strings, parse month, preserve originals, validate counts and amounts, then write typed original-grain partitions. Structural rejection records the locator and error; available original bytes remain recoverable.

The primary exclusion precedence for a given capability is: structural failure, invalid required period, invalid required count, unusable required identity, unresolved duplicate grain, unsupported required code, missing required reference/context, unresolved amount semantics. This ordering makes the exclusion ledger disjoint. Additional flags retain all applicable issues. Capabilities that do not need a particular field skip its exclusion step.

For `count_history`, require usable billing NPI, HCPCS/month mapping, nonnegative released integer line counts and resolved source-grain duplicates. Use the documented source suppression checks, but do not reconstruct suppressed cells. Code changes and preliminary periods remain disclosed context. A bad paid amount alone does not remove an otherwise qualified count row.

`monetary_comparison` is blocked by default for the current source population. Qualification requires a versioned policy with source interpretation, adjustment treatment, code/cohort scope, comparable denominator, unresolved-value handling and reviewer evidence. An analyst cannot authorize qualification by excluding only conspicuously large values.

Reconcile rows at each stage, exclusion populations for every capability, and decimal amount diagnostics separately. Verify distinct source locators after curation. Save duplicate-grain diagnostics before allowing aggregation; identical visible rows are not automatically redundant claims.

Iteration 05 materializes a declared complete cohort within a versioned row budget (100,000 by default, explicitly overridable). Oversized or interrupted inputs fail rather than returning partial assessments. Complete sorted locator manifests cover primary exclusions and overlapping flags. Full-source qualification must measure an adequate bound or introduce out-of-core execution; splitting a public spending grain across arbitrary chunks cannot establish duplicate resolution.

Quality assessment scope hashes include the capability so count and monetary assessments can coexist for one revision and check version. The root scope hash identifies their shared declared population independently of capability. Count eligibility requires a passed suppression check; failed checks block even when some rows remain selected. Ordinary invalid-count rows can be excluded with disclosed coverage.

Capability decisions pin the complete quality scope and input assessment. Monetary approval covers the root scope, not a dashboard-filtered subset, and includes interpretation, adjustment, denominator, unresolved-value and reviewer evidence. Approval records and the explicit run timestamp come from trusted pipeline configuration; the future API authenticates reviewer authority. Quality issue artifacts are a separate namespace from anomaly candidates. Catalog writes publish the verified complete issue artifact before atomic immutable assessment/decision records; failed catalog transactions leave no partial result.

## Temporal joins

Precompute role-aware NPI/month coverage for a bounded requested window. Match enrollment records with `EXISTS` or aggregate matches into one result per subject/month; never multiply fact cells. Merge intervals only within identical interpreted program/state/status scope. Overlapping contradictory statuses return conflict, not arbitrary latest-row selection.

Return `known_overlap`, `no_public_match`, `conflicting_status`, `boundary_ambiguity`, `unusable_identity`, or `insufficient_history`, with matching locators. Activity state is unknown in the spending sources, so a state-specific reference cannot establish payable status for every observed line. Actions after the observation window appear as later context. A midmonth action cannot allocate monthly lines before/after the date.

## Partitioning and backfills

Partition typed spending facts by revision/month with files sized after measured compressed output; target approximately 128–512 MiB where volume supports it, rather than per-provider files. Features use a separate snapshot/month layout. Enrollment partition strategy is benchmarked for temporal lookups and does not rewrite its original grain.

Whole-file replacements produce new revision identities. Compute monthly content summaries and compare logical inputs to identify reusable downstream work. A changed month invalidates every rolling evaluation window containing it, affected temporal matches, evidence and fitted models. A changed reference invalidates dependent assets even when spending bytes are unchanged. An adapter/policy change invalidates all affected outputs. A reused artifact's manifest still records the new run's dependency resolution.

Backfill requests specify revision IDs, reference IDs, policy/config versions and requested partitions. Produce an invalidation preview, run privately, compare populations/signals against the prior snapshot, then publish a new version. Do not replace evidence in existing cases.

## Publication protocol

1. Write outputs to a unique staging prefix. Close DuckDB writers and all buffered file handles.
2. Calculate hashes and validate every referenced object, row-set and trigger. Write the final completion manifest last.
3. Place completed artifacts at immutable content-addressed paths. Local files use atomic rename on one filesystem; object stores use completed objects and a manifest, without assuming directory rename.
4. In one PostgreSQL transaction, insert the ready snapshot, compact signal index and evidence references. A uniqueness collision is acceptable only when immutable payload hashes match; otherwise fail integrity verification.
5. Activate a named channel only when its expected generation matches. A ready historical/backfill snapshot need not become active. A stale concurrent publisher remains ready and does not displace a newer chosen release.
6. Record publication outcome and retain the prior version.

Snapshot registration can use staged compact index rows to avoid an excessively long final transaction. Analysts only query signals whose snapshot is ready; the final readiness change and channel pointer update commit together. Cancellation before that transaction leaves no visible partial results. Cancellation after commit cannot undo publication; retire through a separate recorded operation.

## Recovery

A reconciler compares run state, Dagster state, completion manifests and catalog readiness. It can resume publication of a fully verified build or mark an incomplete build failed. Retry uses a new attempt ID under the same fingerprint and never overwrites completed objects. Lease expiry permits dispatch retry, not blind concurrent writers in the same build directory. Check run ownership/fencing token before outputs or publication.

Retain failed staging for seven days by default, configurable. Preserve referenced evidence indefinitely until an explicit retention policy permits removal. Garbage collection uses a catalog inventory, grace period and recheck before deletion. Never derive deletion solely from file age.

## Iteration 06 local execution contract

Count input envelopes pin a complete typed-facts artifact, quality policy/ledger, count capability record and foundation check outcomes. Run fingerprints include the facts hash, ledger/decision identities, sorted revision/reference/policy/configuration sets, transform commit, dependency lock and runtime. The provisional feature snapshot uses this fingerprint; catalog readiness and channel activation remain the later publication step.

Monthly models aggregate qualified released lines across servicing cells at billing NPI/program/HCPCS/month. They do not aggregate beneficiary counts or fill absent months. Full lineage includes physical locators, exclusions and the expression hash. Selected normalized NPIs must match their qualified raw identifiers.

The local runner admits one analytical build per configured build root. Each run/attempt claims a permanent owner/input marker and a nonblocking writer lock; new owners or semantic inputs require a new attempt/run. No lease expiry grants takeover. dbt writes have an additional lock per private database, four initial threads, explicit memory/spill ceilings and a timeout. Orchestrated count artifacts are fenced before publication. Retry verifies source and completed output artifacts. Completed local execution receipts do not imply a ready or active catalog snapshot.

## Iteration 08 evidence and ready-release contract

`package_evidence` receives a strict context containing the original source artifacts, reviewed adapters and normalization policies, complete count inputs and pinned feature/batch context. It verifies every original physical row against typed facts, reconciles every monthly grain, line total, cell count and contributor assignment to qualified original-backed cells, recomputes the qualified count trigger, and freezes all required exhibits plus complete source-cell lineage. Preview truncation is limited to 1,000 rows and never truncates lineage. Bundle IDs hash a completion payload excluding its own ID and manifest-file reference; the separately content-addressed manifest file contains that exact payload. Retention dependencies include original sources, typed facts, monthly features and lineage. Read-only reproduction uses retained artifact directories rather than obsolete private build folders.

`prepare_snapshot` accepts a closed analysis artifact, the evidence context, verified bundles and an explicit publication-run UUID. It verifies a read-only DuckDB `signal_index(signal_id, bundle_id, payload_json)` and `evaluation_index(evaluation_id, payload_json)` against the pinned evaluation. The final ready snapshot identity binds the feature-manifest identity, evaluation identity, analysis bytes and bundle identities. Provisional feature snapshot IDs remain recorded separately; configuration/evidence changes cannot reuse a feature-only ready identity. Completion manifest hashes exclude their own hash and separately hashed manifest-file artifact.

`publish_snapshot` revalidates original sources, qualification, all monthly aggregates and contributor assignments, calculations, analysis and manifest bytes before entering the catalog transaction. Artifact registration uses a global content order to prevent lock inversions between concurrent publishers. Immutable evidence, evaluation references, snapshot membership and retention edges are committed with readiness and optional generation-checked activation. Zero is the expected generation for creating a new channel. A stale publisher receives a ready historical snapshot with `activated=false`; it does not change the pointer. Identical IDs with different immutable payloads fail integrity checks. Reusing a signal with different evidence requires a new reviewed signal contract; existing evidence is never replaced. Fenced orchestration contexts retain their owner-token check before readiness. Existing caller transactions retain rollback ownership.

The iteration uses additive migration `003_signals_evidence.sql` because migration `002_quality_payloads.sql` already exists. Detailed per-unit evaluations remain in complete hashed artifacts; PostgreSQL stores compact evaluation summaries, signal records, immutable snapshot membership and retention dependencies. Clean snapshots also retain their original/typed/feature inputs. Cases are not created by publication.

## Iteration 14 invalidation preview

`plan_backfill` accepts two immutable complete logical-input Parquet artifacts and a declared dependency DAG. It scans every row within explicit ceilings, hashes monthly multisets without collapsing duplicates, and rejects missing month values or incomplete schema projections. Removed months remain absent. Adapter/policy/configuration/transform/lock/runtime changes invalidate all declared assets; reference changes propagate through declared reference consumers. Cache reuse requires an exact resolved dependency fingerprint and verified artifact. The preview remains private and retains the old snapshot; existing builders must execute scheduled assets before verified publication. Candidate differences compare supplied pinned analysis identities and do not claim an evaluation was run by the planner.

## Iteration 14 recovery ownership

`reconcile_run` addresses the accepted analytical request UUID. Dagster execution IDs derive from the outbox run key; publication manifests retain their own UUID and fingerprint namespace. `claim_recovery_attempt` serializes ownership under the request lock. First attempts attach to the original deterministic dispatch key; a reconciled missing/terminal executor after lease expiry permits a new generation with a new key and token. Expiry alone never grants takeover or publication. The operator calls `observe_executor` against its persistent Dagster instance and renews the same owner with `renew_recovery_lease`; retries use private build directories and the existing local writer fence.

Started executions repair lost acknowledgements. Successful complete outputs must match the accepted revision/reference/scope/rule configuration, then pass existing source replay and hash verification. Publication and request completion share a PostgreSQL transaction. Recovery registers historical ready snapshots without channel activation, preserving prior pointers and case evidence. Cancellation waits for executor termination before marking a request terminal; publication committed with request completion cannot be undone by a later executor cancellation.

Recovery is a trusted operator/worker interface, not a new HTTP endpoint or an automatically scheduled daemon. The deployment operator integrates these functions with its persistent Dagster launcher; deployment and live recovery qualification remain iteration 15.

The dispatcher holds a shared pilot advisory session fence across submission/cancellation RPCs; recovery takes the corresponding transaction fence before changing ownership. Recovery atomically retires pending/leased dispatch, records the current generation key in the outbox and clears the obsolete lease token. Cancellation dispatch includes acknowledged requests awaiting cancellation and addresses that current key. A caller receives a busy/conflict outcome while an external dispatcher RPC remains in flight, even after its row lease expires. This preserves the pilot's single analytical dispatcher boundary.
