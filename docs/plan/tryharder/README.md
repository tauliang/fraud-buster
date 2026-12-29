# Tryharder: population pipelines, fraud ML and cluster investigation

Status: core software iterations 1–12 implemented; final verification and evidence-dependent acceptance are recorded separately, October 20, 2026. Full-population qualification and feature construction have run; independently corroborated fraud discovery remains unmet. Branch: `feat/tryharder`. Outcome ticket: [#77](https://github.com/tauliang/fraud-buster/issues/77).

Read the [design](../../design/TRYHARDER_INVESTIGATION.md) first. It defines cluster credibility, source/manifest contracts, model settings, limits and review requirements. This plan adds ML and relationship-cluster delivery to #77's individual-lead goal. The extra cluster objective is not already an accepted historical finding.


GitHub tracking: [epic and native story dependency map](GITHUB_ISSUES.md).

Follow-up: [Gap closure implementation plan](GAP_CLOSURE.md) covers unfinished real-data execution, reference qualification, review availability and evaluation safeguards in ten iterations.

## Delivery sequence

| Iteration | Deliverable | Depends on | Acceptance evidence |
|---|---|---|---|
| 1 | Protocol and manifest contracts | — | Closed schemas, policy hashes and invalid-configuration tests |
| 2 | Full-source, out-of-core qualification | 1 | All 238,015,729 HCPCS source cells reconciled; cross-partition duplicates handled |
| 3 | Dated identity, exclusion and case references | 1 | Identity/date/coverage facts and a frozen benchmark split |
| 4 | Real count features, hypotheses and observed edge tables | 2, 3 | Full declared feature coverage and first deterministic candidate report |
| 5 | Qualified live anomaly training/scoring | 4 | Train-only transforms, all eligible observations scored, preserved fixture gates |
| 6 | Descriptive similarity clusters | 5 | HDBSCAN groups/noise with scoped population and no fraud label |
| 7 | Observed relationship communities | 4, 5 | Bounded complete declared neighborhoods, Louvain and stability exhibits |
| 8 | Evidence-based cluster assessment | 3, 6, 7 | Eligibility reasons; provisional versus corroborated member/cluster states |
| 9 | Independent benchmark and model evaluation | 4, 5, 8 | Frozen-budget comparisons, leakage tests and explicit promotion decision |
| 10 | Immutable cluster packages and atomic publication | 8, 9 | Reproducible snapshots and rollback/retention tests |
| 11 | Analyst cluster workspace and existing case integration | 10 | Authorized graph, member evidence, independent review and verified export |
| 12 | Orchestrated real-data campaign and final findings | 1–11 | Full-source coverage, measured runtime, investigator outcomes and final dossiers |
| 13, conditional | Supervised investigation-priority ranking | 9, 11, 12 and qualified labels | Entity/time-disjoint label support and incremental held-out review yield |

The executable plans are split by subsystem:

- [01 — Data and reference pipelines, iterations 1–4](01_DATA_PIPELINES.md).
- [02 — ML, clustering and evaluation, iterations 5–9](02_ML_AND_CLUSTERS.md).
- [03 — Evidence, application and real investigation, iterations 10–12](03_DELIVERY_AND_INVESTIGATION.md).
- [04 — Conditional supervised ranking, iteration 13](04_SUPERVISED_RANKING.md).

References can be developed alongside source qualification after iteration 1. Similarity and graph analysis can progress independently once their interfaces exist. These are dependency opportunities, not instructions to start parallel agents. Each iteration gets a separate implementation commit and a reviewable verification record.

## What the analyst receives

A cluster view shows actual provider-role edges, a time slider, stable versus changing memberships, individual concerns, contextual neighbors, model explanations and independent-source facts. It also shows boundary/missing-data coverage, the applicable suspected mechanism, benign explanations and a provisional/reviewed status. The analyst can inspect original cells, open a pinned case, record a distinct second review and export the complete cluster evidence.

The investigation target is at least one credible cluster with three distinct NPIs, three observed months and at least two individually corroborated potential-fraud leads. Feature similarity, model agreement, graph density or an adverse action against a single neighbor cannot establish that result. If none qualifies, publish what was searched and why it failed; leave the investigative identification goal unmet.

## Execution rules

- Follow the design's contracts and existing repository invariants. No raw/derived data or model binaries enter Git.
- The initial live protocol is frozen after reference qualification and before ranked production results are examined. Changing thresholds, references or scope creates a new protocol ID and a new result set.
- Fixtures demonstrate correctness. Only actual source runs, measured coverage and investigation evidence satisfy real-data acceptance.
- Run focused RED → GREEN tests per iteration, then affected regressions. Final delivery requires the Python suite with >=80% coverage overall and >=80% branch/statement coverage for each new analytical module; frontend coverage/build and browser workflows must also pass locally.
- Do not treat an 8 GiB/four-hour budget as a measured result. Report hardware, model/graph scope, incomplete partitions and budget misses.
- If a source/reference interpretation or reviewer is unavailable, emit a named blocked/provisional result and continue independent qualified work. Do not bypass existing live-activation restrictions.
- No deployment, restricted-data access, external provider contact or referral is implied by this planning task.

## Scope decisions

Initial models are scikit-learn Isolation Forest, optional LOF novelty scoring, HDBSCAN descriptive groups and NetworkX Louvain communities. Keep the current sklearn 1.7.2 lock and add a separately tested NetworkX 3.6 pin to the optional model lock. Do not start with a neural network, GNN, supervised fraud probability or a new graph database. Iteration 13 introduces a supervised supported-concern ranker only after sufficient independent labels exist; it is not a fraud-probability classifier.

Per-iteration changes and checks are recorded under `docs/implementation/TRYHARDER_01.md` through `TRYHARDER_12.md`. See [the real-data investigation record](../../investigations/tryharder/README.md) for measured population coverage, deterministic screening results and unmet evidence requirements. Conditional iteration 13 remains deferred until qualified labels exist.
