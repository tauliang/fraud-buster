# Data and Reference Pipelines Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build complete source-qualified investigation inputs and the first deterministic population findings.

**Architecture:** Extend the existing immutable artifact and case infrastructure with closed, source-qualified investigation stages. Keep pipeline manifests and external Parquet artifacts separate from catalog/review state. Earlier stages remain useful when later ML or graph capabilities are blocked.

**Tech Stack:** Python 3.12, Pydantic, PyArrow/Parquet, DuckDB/dbt, PostgreSQL, Dagster; scikit-learn 1.7.2 and NetworkX 3.6 in the optional model lock; existing FastAPI and React/Cytoscape for delivery.

**Spec:** [Investigation and cluster design](../../design/TRYHARDER_INVESTIGATION.md). Also read [the execution overview](README.md), [existing execution contracts](../EXECUTION_CONTRACT.md), and [issue #77](https://github.com/tauliang/fraud-buster/issues/77).

## Global Constraints

- Python 3.12; existing optional scikit-learn 1.7.2 lock; NetworkX 3.6 added only to the optional model environment.
- Full HCPCS source baseline: 238,015,729 cells; primary evaluation 2018–2023; preliminary 2024 reported separately.
- Whole-build envelope: 4 threads, 8 GiB peak RSS, DuckDB 2 GiB, spill 20 GiB; four-hour cold population-pass target, measured before claiming success.
- At most 24 features; train at most 20,000 sampled observations per peer cohort, with >=100 distinct training providers; score all eligible observations in <=50,000-row batches.
- Descriptive HDBSCAN input <=20,000 observations; graph neighborhoods <=10,000 nodes and <=100,000 edges. Over-budget stages return blocked results, never apparently complete truncations.
- Canonical protocol/model/source identities and original publisher coordinates are retained. Failed partitions, unknown intervals, missing months and unreviewed labels never become clean zeros.
- Credible cluster policy: >=3 distinct resolved NPIs, relevant connections and >=3 observed months, stability Jaccard >=0.60, and >=2 individually corroborated potential-fraud concerns; independent review required. No guilt by association.
- Model scores, membership strength, similarity and density are not fraud probabilities. Monetary losses and restricted-data conclusions remain unavailable.
- Every stage uses the closed InvestigationManifest contract from iteration 1; every artifact uses existing ArtifactManifest. New interfaces below accept/return JSON-compatible dict[str, object] manifests unless otherwise specified.
- Existing fixture-only model APIs remain blocked for live data. Add a qualified live boundary; never weaken the existing gate.

## Review Focus

1. Duplicate visible grains split across publisher row groups: resolve at full-grain partitions, conserve originals (iteration 2).
2. Historical reference gaps, reinstatement and future actions: unknown stays unknown, no join multiplication or hindsight leakage (iterations 3, 5).
3. Large billing hubs and same-NPI role aliases: no manufactured connected fraud cluster, no hidden graph truncation (iterations 7, 8).
4. Biased labels or known cases reused in tuning/evaluation: held-out/entity separation and unlabeled controls are explicit (iteration 9).
5. Corrupt model/evidence bytes and unauthorized cluster members: fail or deny without leaking members or replacing prior case evidence (iterations 5, 10, 11).

Paths marked Create are proposed files; paths marked Modify already exist. Synthetic fixture construction belongs in each named test module or its explicitly listed conftest. Do not depend on undeclared fixture helpers. Use the named contracts and exact payload fields, not new ad-hoc envelopes.

---

## Iteration 1: Closed protocols and investigation manifests

**Depends on:** none.

**Files:**
- Create: `src/fraud_buster/investigations/__init__.py`, `src/fraud_buster/investigations/contracts.py`, `src/fraud_buster/investigations/protocol.py`.
- Create: `config/investigations/tryharder.v1.json` and `tests/unit/investigations/test_protocol.py`.

**Interfaces:**
- `freeze_protocol(config: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `protocol`, with `payload.config` and pinned reference/source IDs.
- Define `InvestigationConfig`, `InvestigationManifest`, closed stage payload schemas and canonical manifest hashing as specified in the design. Later modules import these models; they do not redefine them.
- Settings reuse validated external roots and add the design's investigation budget fields through explicit validation.

- [ ] **Step 1 — Write failing tests:** Define complete valid/invalid configuration dictionaries in the test module. `test_protocol_rejects_unknown_fields_and_unsafe_paths` rejects unknown keys, symlinks and overlapping raw/build/artifact roots. `test_policy_change_changes_protocol_id` asserts identical config produces the same ID, changing the seed or date interval changes it, and absolute private paths do not appear in public summaries. `test_invalid_partition_or_model_budget_is_rejected` checks zero/negative limits and missing source/reference pins.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/unit/investigations/test_protocol.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Implement closed models for every payload used below: protocol config; qualified `typed_partitions`, `row_sets`, `duplicate_groups`; references `identity_facts`, `interval_facts`, `case_benchmark`, `family_mapping`; features `feature_partitions`, `edge_partitions`, `rule_candidates`; scores `model_artifacts`, `score_partitions`, `selection`; similarity `memberships`; communities `graphs`, `memberships`, `stability`; assessments `clusters`, `member_assessments`; evaluation `metrics`, `promotion`; packages `bundles`, `retention_dependencies`; published `cluster_snapshot_ids`; campaign `stage_manifests`, `findings`. Include `known_at` on reference facts, declared feature grain, training/split protocol, seeds, independent-evidence rubric and graph completeness rules. Synthetic protocols can be tested now; freeze the production protocol only after iteration 3 pins actual references.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/unit/investigations/test_protocol.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_01.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: define versioned fraud investigation protocols"`.

## Iteration 2: Out-of-core full-source qualification

**Depends on:** 1.

**Files:**
- Create: `src/fraud_buster/investigations/curation.py`, `src/fraud_buster/investigations/partitions.py`.
- Modify: `src/fraud_buster/quality/validation.py` only for a separate partition-manifest validation path; preserve existing bounded ledger behavior.
- Create: `tests/integration/investigations/test_curation.py`.

**Interfaces:**
- `qualify_population(protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `qualified`, `payload.typed_partitions`, `payload.row_sets` and `payload.duplicate_groups`.
- Inputs name existing raw files and pinned source baselines through protocol config; output partition descriptors include complete original locators and partition-tree/checkpoint IDs.

- [ ] **Step 1 — Write failing tests:** Write synthetic publisher Parquet in `tmp_path` with duplicate complete visible grains across different row groups, invalid identifiers/counts and a forced oversized bucket. `test_cross_row_group_duplicates_are_quarantined` asserts all physical rows survive in selected/excluded manifests and duplicates do not contribute to qualified sums. `test_missing_partition_blocks_complete_population` asserts interrupted/over-budget partitions cannot yield state complete. `test_restart_reuses_only_verified_partitions` corrupts a checkpoint and requires recomputation or failure; it never adopts mismatched hashes.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_curation.py tests/unit/quality -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Verify whole-file hashes, byte/row baselines and exact adapter schemas before curation. Stream original-locator batches, repartition by full visible grain into initially 256 SHA-256 prefix buckets and recursively split oversized buckets. Perform duplicate checks after co-location; preserve every original cell and disjoint exclusions. Emit compact manifests referencing external Parquet row sets rather than materializing locator lists in RAM. Extend validation through an explicitly versioned partition contract, not by pretending the old bounded ledger validated a full file. Measure peak RSS and spill. Do not register a publishable complete population if any expected bucket is absent.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_curation.py tests/unit/quality -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_02.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: qualify full source populations out of core"`.

## Iteration 3: Dated references and observable case benchmark

**Depends on:** 1.

**Files:**
- Create: `src/fraud_buster/investigations/references.py`, `src/fraud_buster/investigations/benchmarks.py`.
- Create: `config/investigations/reference-sources.v1.json`, `tests/integration/investigations/test_references.py`.
- Reuse: `src/fraud_buster/ingestion/contracts.py` and existing artifact storage; new source adapters must use explicit official-host allowlists.

**Interfaces:**
- `qualify_references(protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `references`, with `payload.identity_facts`, `interval_facts`, `case_benchmark`, `family_mapping`.
- Fact rows carry identity/role/program, effective_start/end, known_at, source artifact, match basis and explicit coverage status. Benchmarks carry case disposition, conduct dates, exact NPI evidence, observability and frozen split assignment.

- [ ] **Step 1 — Write failing tests:** Define source snippets and fact tables locally: exclusion followed by reinstatement, missing NPI/history, a waiver, later Medicare action, duplicate matching records and a case without exact NPI evidence. `test_exclusion_history_does_not_become_blanket_medicaid_ban` distinguishes applicable, boundary and unknown contexts. `test_reference_join_conserves_source_rows` requires identical source cardinality with repeated action rows. `test_case_without_verified_identity_is_not_a_positive_label` keeps unresolved and allegation-only cases outside the established-fraud benchmark. `test_known_at_blocks_historical_leakage` excludes facts not yet observed at simulated scoring time.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_references.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Pin public NPPES, available OIG exclusion/reinstatement records, applicable code mappings and original case documents. Missing historical coverage blocks only affected interpretations. Qualify code-family definitions and keep organization relations separate from addresses. Curate 10–20 potential case records and freeze at least five eligible held-out cases before model tuning; if fewer exist, record insufficient benchmark support. Resolve current versus historical metadata and preserve waivers/reinstatement. Re-freeze the production protocol with the actual qualified reference IDs before iteration 4's real ranked run.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_references.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_03.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: qualify dated fraud investigation references"`.

## Iteration 4: Count hypotheses, feature partitions and observed role edges

**Depends on:** 2 and 3.

**Files:**
- Create: `src/fraud_buster/investigations/features.py`, `src/fraud_buster/investigations/hypotheses.py`, `src/fraud_buster/investigations/edges.py`.
- Reuse: `src/fraud_buster/detection/growth.py`; do not change existing rule semantics silently.
- Create: `tests/integration/investigations/test_features.py`.

**Interfaces:**
- `build_investigation_features(qualified: dict[str, object], references: dict[str, object], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces stage `features` with `feature_partitions`, `edge_partitions`, `rule_candidates`.
- Feature rows key billing NPI/code/month; edges key role-aware endpoints/code/month; both retain compact source-row-set manifests.

- [ ] **Step 1 — Write failing tests:** Use synthetic source cells with repeated beneficiaries across servicing cells, a missing baseline month, legitimate large-group growth and an excluded individual appearing in different roles. `test_cell_beneficiary_ratios_do_not_use_summed_unique_counts` asserts ratios are calculated at original cell grain. `test_missing_history_is_not_zero_growth` requires not-evaluable windows. `test_role_edges_are_not_ownership_edges` checks edge type and exact locator coverage. `test_feature_and_edge_outputs_reconcile_qualified_population` checks no row loss/multiplication and named exclusion totals.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_features.py tests/unit/detection -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Build the design's <=24 count/coverage features and exact deterministic screens via external-memory SQL. Audit windows before scoring; preserve optional missingness and preliminary-period labels. Build full observed HCPCS billing→servicing edge tables and global degree/strength summaries. Run a first real-data deterministic report with full source accounting and candidate explanations; ML is not a prerequisite. Source status matches remain potential policy/context concerns until corroboration. Exclude monetary features and unavailable clinical claims. Do not sum cell beneficiary counts across cells.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_features.py tests/unit/detection -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_04.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: build population investigation features and edges"`.
