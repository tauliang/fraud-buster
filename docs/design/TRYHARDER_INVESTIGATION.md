# Evidence-led fraud investigation and cluster design

Draft for implementation review, October 20, 2026. Implements the direction of [issue #77](https://github.com/tauliang/fraud-buster/issues/77) and the [investigation brainstorm](../research/2026-10-20-fraud-investigation-brainstorm.md). This design expands the ticket with ML and cluster analysis; it does not assert that fraud clusters have already been found.

## Intended result

Deliver a reproducible search of the full HCPCS population, ranked provider and relationship patterns, and investigation dossiers showing which concerns survive corroboration. The investigative goal is at least one credible potential-fraud cluster, rather than a dashboard that labels dense or unusual groups fraudulent. Success is contingent on evidence: if no cluster qualifies, the investigative goal remains unmet and the report must explain the strongest unresolved cases and missing data.

A credible cluster is a proposed investigation category, not a legal conclusion. The initial, frozen eligibility policy requires:

1. At least three distinct resolved NPIs, not three role aliases for the same NPI. Different NPIs do not by themselves establish independent ownership.
2. A connected set of observed provider-role edges or independently verified organizational relationships relevant to a stated suspected mechanism. Feature similarity or a shared address alone cannot connect a credible cluster.
3. Relevant co-occurrence and concerning behavior observed in at least three months, with missing months unresolved. The pattern must survive the hub/scope checks below.
4. At least two distinct NPI members meeting issue #77's potential-fraud dossier rubric, including authoritative corroboration relevant to conduct, exact roles and dates, and investigation of benign explanations. One member's adverse action cannot be attributed to the rest of the cluster.
5. A reproducible evidence package and an independent review disposition. Automated corroboration checks are provisional until the underlying records and scope are verified.

Three members/three months are initial review-policy values, not medically or legally established fraud thresholds. Freeze them before the real scoring run, test sensitivity separately, and do not loosen them to obtain a positive result. Standalone credible leads still count toward #77 even if no multi-provider cluster qualifies.

## Existing system and integration boundaries

Retain Python 3.12, Dagster, dbt/DuckDB, Parquet/PyArrow, PostgreSQL, FastAPI and React/Cytoscape. Reuse immutable artifact storage, canonical identities, source adapters, authorization, asynchronous jobs and case review. Do not create a second case system.

Current `quality/ledger.py` materializes a bounded cohort. Current `models/experiments.py` limits populations to 10,000 observations and explicitly blocks live activation. Existing relationship features concern qualified NDC co-occurrence. None of these boundaries can be bypassed by raising a row limit or changing `activation` strings. Add a separately tested, source-qualified investigation pipeline and model runner; retain fixture behavior.

PR #76 is open, not assumed merged. Its real-data projection/export work is a reference, not a hidden dependency. An implementation on this branch must provide parent-source identity and coordinate retention itself or deliberately integrate reviewed code without overwriting main.

## Pipeline

```mermaid
flowchart TD
    S[External raw HHS files] --> I[Verify hashes, schemas, row counts]
    R[Public reference records] --> V[Versioned identity and interval qualification]
    I --> Q[Out-of-core quality ledger and duplicate-grain resolution]
    Q --> F[Monthly and rolling count features]
    V --> F
    Q --> E[Full observed role-edge tables]
    F --> B[Deterministic hypothesis screens]
    F --> M[Train-only transforms and anomaly models]
    M --> H[Descriptive HDBSCAN similarity groups]
    B --> C[Bounded candidate selection with full score coverage]
    M --> C
    E --> G[Complete declared candidate neighborhoods]
    C --> G
    G --> L[Louvain relationship communities]
    H --> D[Evidence and stability assessment]
    L --> D
    V --> D
    D --> X[Corroboration and benign-explanation review]
    X --> P[Versioned cluster dossiers and analyst workspace]
```

The population scan and feature/score coverage are distinct from bounded candidate-graph exploration. A candidate subgraph is never described as the full national network.

### Storage, contracts and population accounting

All raw, curated, feature, model and graph artifacts live under configured external roots. PostgreSQL holds manifests, run state, versioned review pointers and catalog rows, not hundreds of millions of source cells. Git holds code, configuration, public method/report summaries and synthetic tests.

New `investigations/contracts.py` defines closed Pydantic `InvestigationConfig` and `InvestigationManifest` models. Public Python stage interfaces accept/return their JSON-compatible `dict[str, object]` forms. Every manifest contains `contract_version=1`, `stage`, `state` (`complete`, `blocked` or `failed`), `manifest_id`, `input_ids`, `config_hash`, `transform_commit`, `dependency_lock_hash`, `as_of`, `artifacts`, `coverage` and `reasons`. Hash the canonical payload excluding `manifest_id`; artifact descriptors use the existing `ArtifactManifest`. Stage-specific data belongs in `payload`, with a closed schema selected by `stage`. Blocked/failed manifests have no publishable result payload.

`coverage` contains original input rows, selected rows, disjoint primary exclusions, missing/unresolved reference coverage, expected/completed/failed partitions and declared population/sampling scope. Feature/score manifests additionally account for eligible, scored, not-evaluable and unselected observation counts. Graph manifests disclose seed selection, requested neighborhood semantics, external degrees and graph completeness. Finality requires all expected input partitions verified; a resource failure cannot produce an empty clean result.

Preserve source artifact hash, original row group, within-group offset and physical ordinal through normalization. Partition typed data by a canonical digest of dataset revision, normalized billing NPI, normalized servicing NPI, exact HCPCS and service month (not the counts, amounts or locator fields), so duplicate visible grains are co-located across source row groups. Use SHA-256 prefix partitions, initially 256 buckets; recursively subdivide over-budget buckets and record the partition tree. Resolve duplicates at the whole visible grain, quarantine ambiguity and conserve source row counts. Never deduplicate enrollment records as though omitted keys were known.

Run the full HCPCS input of 238,015,729 cells across 2018–2024. Verify all four downloaded source baselines but measure each rule's actual coverage separately. Primary evaluation uses 2018–2023; preliminary 2024 is a separately labeled sensitivity set. NDC product analysis remains conditional on dated mappings and adequate role coverage. Monetary features and losses stay disabled pending the existing monetary qualification requirements.

### Reference layer

Pin NPPES identity observations, available OIG exclusions/reinstatements, public case documents, HCPCS definitions and verified organizational relationships. Every fact carries source artifact/URL, observed date, applicable effective interval, role/program scope and identity-match basis. Distinguish `known`, `unknown`, `boundary_ambiguous`, `conflicting` and `unusable_identity`.

Current LEIE does not reconstruct all historical exclusions; current NPPES does not establish historical licensure or organization structure. Unknown coverage stays unknown. State address is not submitting state. A Medicare revocation is context, not a blanket Medicaid prohibition. Use existence joins and verify row conservation. An independent conduct fact must be genuinely external to the spending extract; duplicated T-MSIS views and name/address confirmation are not independent misconduct corroboration.

### Features and ML

The feature unit is billing NPI × HCPCS × observation month, with declared rolling history and retained servicing-role provenance. Separate models by code family and applicable context. Add taxonomy/entity type only where its historical coverage supports use. National peers without payer/state or setting information are descriptive, not clinical benchmarks.

Initial maximum feature count is 24. Start with log released-line volume, same-provider baseline deviation, observed persistence, prior-year deviation when observed, source-cell line-per-beneficiary quantiles, service-mix changes, known-counterparty count and concentration, counterparty churn, and missingness/coverage indicators. Derive beneficiary ratios within the original distinct-count cell grain; never sum beneficiaries to construct a provider-level denominator. Missing required history makes a feature/window not evaluable; optional missing values use train-only imputation and explicit indicators. Do not fit on sanction outcomes, review dispositions, future reference observations or provider names/IDs.

| Method | Role | Initial settings and output |
|---|---|---|
| Existing deterministic growth/context rules | Explainable comparison and hypotheses | Preserve baseline logic; retain exact calculations and reasons |
| Isolation Forest | First live anomaly-ranking model | scikit-learn 1.7.2, 256 trees, max_samples=256, contamination='auto', seed=77, n_jobs=2; `anomaly_score=-score_samples` |
| Local Outlier Factor | Optional complementary local novelty score | Same locked sklearn; novelty=True, 35 neighbors, Euclidean distance; fit training only; skip cohorts with fewer than 100 training observations; scores only unseen observations |
| HDBSCAN | Descriptive similarity groups, not fraud or relationship labels | Same sklearn; min_cluster_size=5, min_samples=5, Euclidean distance, EOM; preserve noise label -1; strength is cluster membership strength, not fraud probability |
| Louvain | Communities in a declared observed relationship graph | Add NetworkX 3.6 to optional model lock; sorted insertion, seed=77, resolution=1.0; deterministic community IDs hash members, graph snapshot and config |

Use train-only log transforms where specified, median imputation plus missingness indicators, and RobustScaler. Parameter fitting, feature selection and score reference distributions use training only. Fit up to 20,000 deterministically sampled observations per peer cohort, stratified by provider and period; store inclusion probabilities and the sample manifest. Score all qualified observations in batches of at most 50,000, never only the training sample. At least 100 distinct training providers are required; otherwise emit `not_evaluable_peer_support`.

Proposed historical split: train 2018–2020; validation 2021; held-out test 2022–2023; preliminary 2024 sensitivity. Report pandemic-era effects explicitly and test a pre-pandemic training sensitivity. Backtest both continuation at existing providers and an entity-grouped holdout that keeps known related NPIs together. Do not market the temporal continuation result as generalization to new providers. All preprocessing is training-only. Historical simulation uses only then-available reference observations; later case outcomes can label evaluation but cannot become past features.

HDBSCAN is fitted separately to each bounded candidate feature cohort using the frozen preprocessing and parameters. sklearn HDBSCAN has no assumed out-of-sample predict step in this design. Its groups describe the declared cohort/window; they are not held-out forecasts. Maximum 20,000 input observations; above that, mark the descriptive clustering stage blocked rather than silently sampling an apparently complete cluster population.

For training, reserve training-distribution summaries and do not fit imputation, scaling or sampling on later rows.

Do not combine incomparable raw scores or let multiple correlated volume features count as independent corroboration. Use separate within-peer ranking channels and a union of up to 250 seeds per service-family/scoring month, reserving half the capacity for deterministic concerns and half for model-only candidates; use deterministic ties, deduplicate, backfill from the other channel, and retain the selection manifest. No model forces a positive fraction of providers to be called fraudulent.

Add supervised investigation-priority ranking only through conditional iteration 13. Its target is independently reviewed, evidence-supported concern versus an independently explained observation; it is not a criminal-fraud label or calibrated prevalence. Require at least 100 positive and 100 explained independent entity groups, with at least 20 of each reserved in a time-ordered entity-disjoint held-out test; validation groups are disjoint as well. Positive labels must name the mechanism, conduct window and authoritative corroboration; explained labels apply to the reviewed mechanism/window, not the provider's entire history. No pseudo-labels from outlier scores, exclusion presence, model predictions or automatically closed cases. Unreviewed observations remain unlabeled.

Use sklearn HistGradientBoostingClassifier (learning_rate=0.05, max_iter=200, max_leaf_nodes=15, random_state=77, early_stopping=False) in the same locked environment and train-only preprocessing. Fit <=100,000 protocol-sampled labeled observations with group weights; no built-in random validation split. Report `review_priority_score`, selection bias and entity/time holdout performance, never a population fraud probability. Run the same incremental-yield promotion gate and keep the model blocked if label/readiness thresholds are unmet. These sample minima are conservative engineering gates, not a guarantee that labels are sufficient or representative.

### Relationships and cluster credibility

Build out-of-core HCPCS billing→servicing edge tables from qualified original cells, preserving code, month, counts and locators. An edge is observed role co-occurrence, not ownership, referral or shared patients. Keep later qualified NDC billing→prescriber edges separate by role/program. Verified ownership/control links are separate provenance-bearing edge types. Feature-similarity edges are visual suggestions only and do not establish credible-cluster connectivity.

For each family/month seed set, select every observed one-hop counterparty, and every observed edge between those selected nodes in the declared service-family/window. Preserve full-graph degree summaries and counts of edges leaving the declared neighborhood. Do not merge same-NPI role nodes into extra distinct members, infer relations from shared addresses or hide self-loops/hubs. Graph limits are 10,000 nodes and 100,000 edges per neighborhood. Oversized neighborhoods return `blocked_graph_budget` with their requested size and a narrower-scope recommendation; no top-edge truncation masquerades as a complete graph.

Run Louvain on a documented undirected analytical view with weights based on observed counts normalized by endpoint strengths; retain original directed edges for evidence. Specifically use w(u,v)=observed_lines(u,v)/sqrt(total_lines(u)*total_lines(v)), combining both directions before computing undirected strengths. Exclude self-loops from community discovery but retain them in source coverage. Pin exact handling of role nodes and external degrees in the graph manifest.

Louvain uses observed role co-occurrence edges only. Verified organization/control links enrich the assessment and may support an explicitly documented cross-community dossier, but are not silently assigned the same weights as count-derived edges.

Test communities against resolution 0.5/1.0/2.0, seeds 77/78/79, observed monthly membership and a hub-removed sensitivity. Require matched membership Jaccard >=0.60 across three observed months and a documented assessment of what changes after removing the top-degree node from the analytical view; no loss of provenance or hiding the original view. Dissolution of a hub-centered group does not prove innocence or fraud. To retain credibility in that situation, require independent records connecting the central mechanism to at least two individually qualified members; hub topology alone cannot qualify the group. Borderline or unstable results remain exploratory. Density alone is never evidence of a scheme. Compare with matched unflagged communities and legitimate large-group examples; report contrasts as descriptive rather than unsupported statistical significance.

A dossier states which members have individual concerns and which are contextual neighbors. Every claim references source facts and dates; an exclusion on one node never propagates misconduct to all connected nodes. Credibility is a rule-and-review result with explicit reasons, not an opaque graph score.

## Evaluation, promotion and evidence

Maintain separate established-case reconstruction, new lead discovery and synthetic software-correctness tests. Start with 10–20 potential public benchmark cases and record disposition/identity/observability exclusions. Reserve at least five eligible cases for a held-out benchmark before tuning; fewer cases block a broad model-promotion claim, not exploratory research. Synthetic clusters test invariants and mechanics only; they do not establish real fraud-detection performance.

Use fixed provider-review budgets of 20 top concerns, 10 borderline examples and 10 randomly sampled unflagged/evaluable controls (or all available members of undersized strata), plus up to 10 cluster dossiers. Deduplicate related windows and related providers for workload accounting. Have two distinct reviewers record dispositions independently, then resolve disagreements. Missing reviewers leave credibility provisional. Measure supported-concern yield by stratum, incremental discoveries, data-defect burden, agreement, coverage, review time and known-case observability. Controls are not certified clean. Do not claim population recall or calibrated fraud probabilities.

A model is promoted from shadow prioritization only if, on a frozen protocol and held-out review budget, it finds at least one additional independently corroborated concern missed by the deterministic selection, has supported-concern yield no lower than the baseline, and passes temporal/entity leakage and subgroup coverage checks. This is an operational pilot gate, not proof of statistical superiority. Inconclusive evidence keeps it experimental. A cluster can be eligible through deterministic evidence even when models fail promotion.

Packages retain member/edge lists, all contributing original-cell references, source and reference artifacts, graph boundaries and exclusions, exact features, model and preprocessing artifacts, model versions/lock hashes, selection policy, scores, stability results, benign-explanation checks and reviewer decisions. Extend existing case export to retain cluster snapshots without treating community IDs as pre-existing signal IDs. Cluster and model publication must use existing immutable-artifact and atomic catalog principles; existing case decisions remain pinned after rescoring.

## Operations and safety of execution

Initial whole-build envelope: 4 threads, 8 GiB peak RSS, DuckDB memory 2 GiB, spill 20 GiB, four-hour target for a cold full-source scan/feature/score pass on declared hardware. Graph and cluster stages have separate measured budgets; training/scoring limits above apply in addition. Qualification must measure these values before claiming performance; a target miss is reported and investigated, not hidden by reducing the population. One active analytical build per host initially.

The December implementation additionally enforces one persistent four-hour wall allocation across the complete campaign, including downstream graph stages and finalization, with an 8 GiB aggregate parent/descendant RSS ceiling. This is stricter than the separate downstream budgets above. Resuming spends only the remaining allocation; completed immutable results may be verified afterward. Review reassessment receives a separate allocation only for authenticated records bound to a completed base. A warm run adopting verified qualification is not evidence of the original cold combined target. Worker/stage attempts are retained separately from completed caches, and scoring reuse independently verifies complete family coverage and exact training/model/selection identities.

Reuse Dagster's asset/run-key and restart conventions. Checkpoint closed partition manifests, hash-verify reuse and invalidate descendants after source/reference/config/model changes. API responses expose authorized subsets only. A cluster response must not leak unauthorized members, member counts, hidden neighbors, evidence or filesystem paths; where authorized aggregate guarantees cannot be made, deny the cluster as a whole. Models must load only locally produced, hash-verified artifacts from trusted roots, never client-supplied pickle files.

## Delivery and acceptance

The three core execution plans contain 12 iterations, with a fourth conditional plan for supervised ranking in iteration 13. All iterations specify dependencies, interface names, tests and commit boundaries. Each iteration has an independently testable output. The first four deliver useful, full-population deterministic investigation data even before ML; ML is not allowed to postpone the initial search.

The final report must reconcile the entire HCPCS source population, account for every scoring and graph scope, reproduce at least one qualifying #77 potential-fraud dossier, and aim to document at least one multi-provider cluster meeting the policy above. If no such result survives, publish the negative/inconclusive result and data requests; do not mark the investigative identification goal achieved. No code or new fraud findings are delivered by these planning documents.

## Technical references

Implementation must use the repository's locked versions rather than silently adopting the current stable API. The cited APIs are the method references; verify exact 1.7.2/3.6 signatures in tests when adding the runner.

- [Isolation Forest](https://scikit-learn.org/1.7/modules/generated/sklearn.ensemble.IsolationForest.html)
- [LOF novelty behavior](https://scikit-learn.org/1.7/modules/generated/sklearn.neighbors.LocalOutlierFactor.html)
- [HDBSCAN](https://scikit-learn.org/1.7/modules/generated/sklearn.cluster.HDBSCAN.html)
- [Train/test leakage guidance](https://scikit-learn.org/1.7/common_pitfalls.html)
- [Louvain](https://networkx.org/documentation/stable/reference/algorithms/generated/networkx.algorithms.community.louvain.louvain_communities.html)
- [Conditional gradient boosting](https://scikit-learn.org/1.7/modules/generated/sklearn.ensemble.HistGradientBoostingClassifier.html)
