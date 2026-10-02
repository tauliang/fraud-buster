# Fiscal Sentry software architecture

Proposed design dated October 2, 2026 for [tauliang/fiscal-sentry](https://github.com/tauliang/fiscal-sentry). Fiscal Sentry is an analyst tool for discovering and investigating possible waste, fraud, and abuse in HHS public data. It should turn reproducible data checks and explainable signals into review cases with supporting evidence and recorded analyst decisions.

The recommended design is a modular application with a batch analytics pipeline. Dagster orchestrates verified source releases; DuckDB and Parquet hold the bulk analytical data; dbt Core manages SQL transformations and tests; PostgreSQL holds the source catalog, run metadata, review cases, and audit events; FastAPI and a React interface serve analysts. Rules are the first detection method. Statistical and network models are extensions to the same evidence contract.

## Scope and design assumptions

The repository was empty when inspected. The existing HHS workspace already contains four verified Parquet files and descriptive profiles: 325,508,388 rows, 3.503 GB compressed. Reuse those files through a configurable data root rather than copy them into Git. [Source manifest](../evidence/hhs-source-manifest.json) and [initial review](../evidence/hhs-initial-review.md) record the baseline.

Assume an initial local pilot used by one to five analysts, with a path to a private shared deployment. Input data arrives as versioned releases and periodic reference snapshots. No streaming claims feed exists in the current sources. The architecture is cloud-portable; it does not assume that a cloud account or restricted claims access has been provisioned.

The current spending window is 2018–2024. Enrollment records describe overlapping segments, while the revoked Medicare file is a February 14, 2026 snapshot. A 2026 download is not a 2026 claims feed. Claims-level duplicates, medical necessity, upcoding, unbundling, or recoverable overpayments need additional records and qualified review.

## Architecture options

| Approach | Benefits | Tradeoff | Decision |
|---|---|---|---|
| Scripts and notebooks | Fast research and low operational overhead | Case management, reproducibility across analysts, and recovery require extra work | Retain for exploratory work and reference checks |
| Modular application with batch workers | Fits existing data, provides evidence lineage and review workflow, and supports local or private hosting | Requires explicit publication and job-management contracts | Recommended |
| Distributed lakehouse and separate services | Supports much larger historical inputs and many simultaneous workloads | Adds catalogs, clusters, service coordination, and operational cost | Introduce after measured workload limits justify it |

The count of rows alone does not require Spark. Benchmark transformations, joins, spill space, and concurrency on the actual corpus before expanding infrastructure. The existing profiling run is evidence that descriptive scanning is feasible, not a benchmark of the proposed complete application.

## Component architecture

```mermaid
flowchart TB
    HHS[HHS public datasets] --> ING[Source adapters and verified ingestion]
    REF[Provider and code reference sources] --> ING
    ING --> RAW[Immutable raw artifacts and manifests]
    RAW --> QC[Schema and data quality checks]
    QC --> ISS[Source data issue queue]
    QC --> CUR[Typed facts and use specific eligibility]
    CUR --> DIM[Provider and temporal reference views]
    DIM --> FEAT[Monthly features and relationship edges]
    FEAT --> DET[Versioned rules and optional models]
    DET --> EVI[Evidence bundles and signal snapshots]
    EVI --> PUB[Transactional publication]
    PUB --> PG[(PostgreSQL catalog and review cases)]
    EVI --> STORE[Immutable analytical snapshots]
    PG --> API[FastAPI application]
    STORE --> QUERY[Bounded analytical query worker]
    QUERY --> API
    API --> UI[React analyst workspace]
    UI --> API
    API --> PG
    ORCH[Dagster orchestration] -.-> ING
    ORCH -.-> QC
    ORCH -.-> CUR
    ORCH -.-> FEAT
    ORCH -.-> DET
    ORCH -.-> PUB
```

| Module | Responsibility | Boundary |
|---|---|---|
| Source adapters | Catalog discovery, release metadata, download, checksums, source documentation | Emit immutable artifact records; source text is treated as data |
| Pipeline control | Asset dependencies, retries, run history, partition selection, backfills | Dagster owns execution state; application catalog owns domain metadata |
| Data quality and curation | Types, identifiers, codes, dates, amount diagnostics, eligibility and reconciliations | Preserve originals; attach explicit flags rather than silently repair semantics |
| Identity and time | NPI matching, reference observations, enrollment intervals, action intervals | Preserve provider roles, program scope, validity uncertainty, and observation dates |
| Feature builder | Same-provider history, code-month peers, relationship concentration | Build bounded tables from qualified populations with full lineage |
| Detection registry | Rules, experimental model versions, prerequisite checks | Emit signals or a recorded blocked/not-evaluable result |
| Evidence publisher | Frozen contributing rows, calculations, comparisons, exclusions, hashes | Publish only complete validated snapshots |
| Case service | Assignment, notes, dispositions, exports, audit history | Transactional application writes go to PostgreSQL |
| Analytical query worker | Provider histories, cohort comparisons, graph neighborhoods | Read immutable snapshots; allowlisted queries with limits |
| Analyst interface | Quality overview, leads, provider drill-down, case review | Always display coverage, dates, limitations, and rule evidence |

## Separate analytical and operational storage

Bulk data belongs in Parquet and DuckDB snapshots. PostgreSQL should store compact catalogs, candidate indexes, case records, and decisions rather than hundreds of millions of source cells. Relationships remain relational edge tables; graph objects are built only for bounded neighborhoods.

A build owns a new private DuckDB file and output directory. It closes the writer before publication. Published files are immutable and opened read-only. Multiple API processes must not write to the same analytical file. Separate build directories also prevent a backfill from locking the snapshot analysts are using. This respects DuckDB's in-process concurrency model. [DuckDB concurrency](https://duckdb.org/docs/current/connect/concurrency)

Publication is a two-step protocol: validate all files and evidence hashes, then commit catalog rows and the active snapshot pointer in one PostgreSQL transaction. A request resolves the pointer once and uses that snapshot for the entire request. Old versions remain addressable for cases and exports. PostgreSQL and object storage do not provide a shared transaction: unreferenced completed artifacts are safe orphans eligible for later cleanup; database references must never precede artifact availability. [PostgreSQL transactions](https://www.postgresql.org/docs/current/tutorial-transactions.html)

## Data pipelines

The pipeline is release-driven. A source adapter first imports the existing verified local files, then supports catalog checks for future releases. It records the source release label and artifact hash separately because a publisher may replace a file without changing its label. A change creates a new revision, never an in-place overwrite.

```mermaid
flowchart LR
    DISC[Discover release] --> FETCH[Fetch or register local artifact]
    FETCH --> HASH[Verify size and hash]
    HASH --> CONTRACT[Validate schema contract]
    CONTRACT --> PROFILE[Profile quality and coverage]
    PROFILE --> FLAGS[Normalize and flag source rows]
    FLAGS --> ELIG[Evaluate analysis eligibility]
    ELIG --> FACT[Publish curated source facts]
    R[Versioned references] --> MATCH[Identity and temporal matching]
    FACT --> MATCH
    MATCH --> BUILD[Build qualified features]
    BUILD --> RULE[Check prerequisites and run rules]
    RULE --> PROOF[Freeze evidence]
    PROOF --> CHECK[Test joins and reconciliation]
    CHECK --> COMMIT[Publish snapshot and candidates]
    PROFILE --> QUALITY[Publish source issue records]
    RULE --> BLOCK[Record blocked analyses]
```

The detailed asset graph, ingestion contract, failure behavior, and backfill procedure are in [DATA_PIPELINES.md](DATA_PIPELINES.md).

### Ingestion and integrity

Allowlist official HTTPS source endpoints; reject unexpected redirects and record the final URI. Stream large files to staging, with bounded retries and resumable downloads that validate byte ranges. Verify published hashes and file sizes before registering raw data. If a source lacks a publisher checksum, compute an observed hash and clearly distinguish local integrity from publisher verification. Capture schemas and methodology with each revision.

Historical spending releases are whole-file snapshots. Partition derived facts by dataset revision and claim month; do not append a replacement historical file to the previous facts. Full input scanning may be required to identify changed monthly partitions. Incremental execution is an optimization after comparison, not an assumption that every update contains new months only.

### Quality and analysis eligibility

Quality is a first-class input to detection. Current observations require these initial controls:

- Placeholder NDC strings account for 99.8024% of the raw NDC amount sum; label and exclude them from product analyses while retaining them for source-quality review.
- Both spending files contain single-cell amounts above $7 trillion; payment-dependent detection remains blocked for an unverified cohort until payment semantics and extreme values are reconciled.
- Missing prescribing NPIs affect 65.85% of NDC cells; known-edge concentration describes the observed subset and must report identifier coverage.
- Enrollment has missing or nonnumeric NPIs and sentinel dates; an unmatchable row has unknown identity rather than a new inferred provider.
- Absence of a suppressed public cell means unknown activity, not zero. The source beneficiary counts are non-additive across cells.

Store flags separately for identifier matching, count-based analysis, monetary analysis, code validation, and temporal interpretation. A payment problem need not block an otherwise valid count-based exploration. A valid hash does not make a dataset fit for every use. Overrides require a reviewer, justification, scope, expiry, and retained original result.

### Identity and temporal enrichment

Use exact validated NPIs first. Validate distinct identifiers once per revision and reuse results, instead of running a Python check on every source row. Preserve billing, servicing, and prescribing roles; equal strings do not make roles interchangeable. Keep organizations distinct from individuals.

Reference data has both effective dates and observation dates. Where effective dates are unknown, do not backdate current addresses or taxonomy into 2018. A provider's address state is not the state paying a claim. Enrollment and sanctions joins use interval existence checks or pre-collapsed match tables, preserving cardinality and source dollars.

Splink is an optional extension when future provider or organization references add names, addresses, and other independent attributes. The present spending files lack those fields, so it cannot fill missing NPIs. Uncertain linkage remains a review proposal until independently confirmed. [Splink](https://moj-analytical-services.github.io/splink/)

### Feature and detection pipelines

Begin with interpretable rules: persistent same-provider utilization changes, source-value diagnostics, observed relationship concentration changes, and temporal status reconciliation. Each rule declares required fields, coverage limits, population filters, time window, and payment prerequisites.

Amount comparisons across providers require defensible peers and payment semantics. State, payer arrangement, units, modifiers, and case mix are absent from these public spending tables; some comparisons must therefore stay exploratory or blocked. Additional claims and state policy data activate more specific waste and abuse modules later.

Experiment with Isolation Forest or other PyOD/scikit-learn detectors only on bounded qualified features. Fit on a training period and score a later holdout; use time-appropriate references to prevent information leakage. Preserve fit cohort, transforms, random seed, model artifact, parameters, and feature contributions or counterfactual comparisons. Anomaly scores are not calibrated probabilities of fraud. [PyOD](https://github.com/yzhao062/pyod), [Isolation Forest](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html)

## Information model

The analytical source of truth retains the original public grains. Aggregated features have a distinct grain and an explicit map back to contributing source rows.

| Entity | Grain or key | Stored information |
|---|---|---|
| DatasetRevision | Source ID plus artifact hash | Release label, schema version, URI, checksums, source window, extraction and observation dates |
| PipelineRun | Run UUID | Input revision set, Git commit, dependency-lock hash, configuration hash, status and timings |
| SourceRow | Artifact hash plus original row ordinal | Stable locator; original source fields or recoverable reference |
| QualityIssue | Check version plus affected scope | Severity, issue code, metrics, row-set reference, resolution and override history |
| AnalysisEligibility | Revision/cohort plus capability | Available, exploratory, or blocked; reasons, policy version and approval |
| HcpcsCell | Billing NPI, servicing NPI, HCPCS, month, revision and source row | Source amounts/counts, normalized identifiers, quality flags |
| NdcCell | Billing NPI, prescribing NPI, NDC, month, revision and source row | Source amounts/counts, code-quality group, quality flags |
| EnrollmentSegment | SourceRow | State, NPI, segment dates, raw status/plan/type and interpretability flags |
| ProgramAction | SourceRow plus enrollment/action identity | Program, action dates, snapshot date, enrollment scope and identity status |
| ProviderObservation | NPI plus reference revision | Observed identity attributes; effective date only when supported |
| FeatureSnapshot | Provider role/code/month/cohort plus build version | Feature values, missingness, denominators, input row-set reference |
| Signal | Rule version, population snapshot, subject role and observation window | Trigger, reason, eligibility, evidence reference, observed exposure |
| ReviewCase | Case UUID | Assigned analyst, grouped signals, lifecycle state and review record |
| EvidenceBundle | Immutable bundle hash | Input manifests, row locators, calculations, exhibits and reproducibility metadata |
| ReviewEvent | Append-only event UUID | Actor, action, prior/new state, reason, timestamp, entity version |

Enrollment has no guaranteed public unique business key. Preserve every source row even when visible fields repeat. For spending, duplicate public-grain rows trigger investigation of the source contract before any deduplication. A physical row locator keeps otherwise identical observations distinguishable.

Do not create one combined HCPCS-plus-NDC expenditure total. Keep amount metrics qualified by dataset, population, source semantics, and deduplication scope. Currency values in API responses are decimal strings. Preserve the original double values and document any cents-rounding policy used for analytical sums.

## Review application

The primary workflow is: select a source snapshot and qualified cohort, inspect ranked leads, open a provider and its time series, compare the exact triggering observations, create or assign a case, record alternative explanations and evidence requests, then review and close or escalate the case.

Three work queues have different purposes: source-data issues, analytical anomalies, and identity/status reconciliation. Rankings use documented priority factors such as persistence, reviewable exposure, data reliability, and corroboration. The interface displays reason codes and evidence rather than a single opaque fraud score.

A provider view shows source roles, coverage by month, observed counts, qualified amounts, code mix, cohort definition, known counterparties, enrollment/action dates, and missing reference information. Graph edges are observed provider-role co-occurrences, not proof of ownership, referral, or shared beneficiaries. Use bounded NetworkX subgraphs and Cytoscape.js rendering. [NetworkX](https://networkx.org/documentation/stable/), [Cytoscape.js](https://github.com/cytoscape/cytoscape.js)

Case state transitions are `open → triaged → in_review → closed` or `ready_for_external_review`. An external-review state requires a second reviewer and a frozen evidence bundle. It does not automatically send anything. Closure dispositions include explained pattern, data defect, insufficient evidence, and supported concern requiring further investigation. Every change records an event and uses optimistic version checks to prevent lost analyst updates.

Analyst feedback is retained as a review outcome, not automatically relabeled as confirmed fraud for model training. Batch evaluations use reviewed controls and borderline cases as well as high-ranked leads.

## API and job boundaries

| Operation | Purpose | Execution behavior |
|---|---|---|
| `GET /v1/datasets` | Source revisions, windows and fitness status | Small PostgreSQL lookup |
| `GET /v1/snapshots/{id}/quality` | Quality coverage and blocked capabilities | Snapshot-specific results |
| `POST /v1/analysis-runs` | Request approved rule/cohort analysis | Returns 202 and a durable run ID; idempotency key required |
| `GET /v1/analysis-runs/{id}` | Status, prerequisite failures and result snapshot | Distinguishes failed, blocked, empty and completed |
| `GET /v1/signals` | Filter and page review leads | Snapshot-pinned, cursor-paginated |
| `GET /v1/providers/{npi}/history` | Time series and source-role details | Qualified precomputed marts or bounded analytical job |
| `POST /v1/query-jobs` | Approved heavier drill-down | Allowlisted templates; result-size, time and memory limits |
| `POST /v1/cases` | Group leads and assign a case | PostgreSQL transaction |
| `POST /v1/cases/{id}/events` | Add review decision or state transition | Actor authorization plus expected entity version |
| `POST /v1/cases/{id}/exports` | Build a reproducible evidence package | Asynchronous artifact job with audit record |

The FastAPI process handles application requests; it does not run a 238-million-row scan inside an HTTP handler. Application outbox records connect run requests to Dagster submissions. Dispatcher retries may deliver twice, so run keys and publications are idempotent. Dagster remains the executor; the outbox is not a second general-purpose job engine. Results remain retrievable if the requesting browser disconnects. [FastAPI](https://github.com/fastapi/fastapi)

## Deployment and operating model

### Local pilot

Use containerized PostgreSQL, the application API, the React UI, and Dagster services, with worker processes accessing a read-only mount of the existing raw data. Put build and evidence outputs in a separate writable data root. Start with one analytics build at a time, four scan threads, and an explicitly configured memory/spill budget. A proposed development envelope is an 8-core machine, 16–32 GB RAM, and at least 50 GB working space; verify it with representative transforms and joins.

Proposed acceptance targets, not measured promises: precomputed lead pages and provider summaries complete within two seconds at the 95th percentile for five simultaneous analysts; expensive queries are asynchronous; a cold run of the four-source baseline completes within a four-hour batch budget with bounded resources. Publish benchmark hardware, data revisions, cache state, and timings before claiming those targets.

### Private shared service

Keep the same module interfaces. Put immutable artifacts in object storage, PostgreSQL behind the application network boundary, Dagster and workers on private compute, and the UI/API behind authentication and TLS. Workers cache required Parquet locally for repeat scans. Serve small analyst marts through PostgreSQL or a separately benchmarked analytical service if remote snapshot downloads make interactive access too slow.

Initial hosting can use a single VM or a small container service. Adopt distributed transforms when corpus growth or batch-window measurements justify them; introduce a cataloged table format when concurrent writers and updates require it. Neither streaming infrastructure nor Kubernetes is a baseline requirement.

### Authorization and audit

Use analyst, reviewer, and administrator roles. Enforce dataset/cohort access on API queries and exports. The public source files are public, while annotations, reviewer identities, and investigation hypotheses can be sensitive. Shared deployments need authenticated access, secret management, backups and append-only review events. If restricted claims arrive later, isolate that data under separately authorized controls before ingestion; the public-data design does not confer approval to process it.

Back up PostgreSQL and immutable evidence together with an inventory of referenced snapshots. Restore tests verify that a case can reopen its original bundle and source revisions. Application audit events are append-only through restricted roles; export a hashed ledger periodically to an independently retained store for tamper detection. This is a documented integrity control, not a claim that a database administrator cannot alter any record.

## Operational measurements

Record bytes and rows by revision, checksum failures, contract failures, quality populations and exclusions, missing-identifier coverage, invalid code coverage, join expansion factors, blocked rules, run duration, peak memory, spill bytes, candidate counts, and publication failures. Analysis dashboards distinguish unavailable results from zero findings. Alert operators on pipeline or integrity failures; schedule catalog polling only when the deployment operator enables it.

For investigation performance track actionable-lead yield, explained/data-defect outcomes, reviewer agreement, review time, and stability under threshold changes. Measure recall only against a suitable reference standard. Monitor selection bias because only public unsuppressed activity is observable.

## Delivery stages and acceptance gates

| Stage | Scope | Acceptance gate |
|---|---|---|
| 1 Data foundation | Import existing artifacts, manifests, schemas, quality checks and source issue queue | Reproduce the four baseline row counts; fail corrupt artifacts and schema changes; reconcile all quality populations |
| 2 Qualified analytical snapshots | Typed facts, NPI checks, date handling, reference observations, volume history and edges | Preserve source grains; show deterministic features and join cardinality checks; block unsupported capabilities |
| 3 Rules and evidence | Same-provider volume-change screen and status-reconciliation screen | Every signal has immutable evidence; boundary dates and missingness behave correctly; monetary prerequisites are enforced |
| 4 Analyst workflow | Quality views, leads, provider drill-down, cases, assignment, dispositions and exports | Two analysts can review safely; duplicate run delivery produces no duplicate signals; old cases retain their snapshot |
| 5 Evaluated extensions | Qualified monetary comparisons, optional PyOD models, relationship analyses and optional linkage | Validate prerequisite references and cohorts; compare reviewer yield to rules; preserve evaluation and model versions |

The first useful vertical slice is one verified dataset revision → quality flags → qualified count-based features → one rule → frozen evidence → a reviewed case. Add complexity only after that slice demonstrates reproducibility and review value.

Testing details, pipeline contracts, and tool decisions are in [DATA_PIPELINES.md](DATA_PIPELINES.md), [DETECTION_AND_REVIEW.md](DETECTION_AND_REVIEW.md), and [OPEN_SOURCE_TOOLS.md](OPEN_SOURCE_TOOLS.md). These documents define proposed behavior; implementation and deployment are subsequent work.
