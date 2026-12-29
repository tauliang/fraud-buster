# Cluster Delivery and Real Investigation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver pinned analyst cases and a measured real-data investigation with evidence-backed outcomes.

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

## Iteration 10: Immutable cluster evidence and atomic catalog publication

**Depends on:** 8 and 9.

**Files:**
- Create: `src/fraud_buster/investigations/evidence.py`, `src/fraud_buster/investigations/publication.py`.
- Create: `migrations/011_investigation_catalog.sql`, `tests/integration/investigations/test_publication.py`.
- Reuse: existing artifact storage, catalog transaction and retention conventions; do not mutate count-bundle contracts casually.

**Interfaces:**
- `package_clusters(assessments: dict[str, object], evaluation: dict[str, object], inputs: list[dict[str, object]], protocol: dict[str, object], settings: dict[str, object]) -> dict[str, object]` produces a verified immutable package manifest, stage `packages`, with `payload.bundles` and `payload.retention_dependencies` defined in iteration 1.
- `publish_clusters(connection, packages: dict[str, object], channel: str, expected_generation: int) -> dict[str, object]` produces stage `published`, `payload.cluster_snapshot_ids`.
- Migration creates investigation run/snapshot catalog, channel generation and case→cluster immutable pin tables, referencing existing case/artifact IDs. It does not create a second review system.

- [ ] **Step 1 — Write failing tests:** Use the existing isolated `db` and `tmp_path` fixtures, with locally constructed valid/corrupt manifests. `test_publication_is_atomic_and_idempotent` rolls back after injected registration failure and preserves the old active snapshot. `test_cluster_evidence_reproduces_members_edges_and_parent_locators` independently reconstructs exact features/edges/member mapping from retained inputs. `test_missing_reference_or_model_artifact_blocks_publication` fails before activation. `test_retention_protects_case_pinned_cluster_dependencies` preserves source maps, reference and model artifacts after newer runs.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_publication.py tests/integration/catalog tests/integration/evidence -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Freeze exact input/reference/row-set/model/selection/stability/review artifacts, complete member and edge lists, graph boundaries, explanation records and publisher-coordinate mappings. Include manifest hashes and trusted-root checks. Recompute packages against frozen inputs before catalog registration, and register all dependency edges atomically with expected-generation checks. Use distinct snapshot and cluster IDs; never reinterpret a cluster ID as an existing signal ID. Candidate packages may remain provisional; model promotion is recorded separately from whether a package is valid.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_publication.py tests/integration/catalog tests/integration/evidence -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_10.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: publish reproducible investigation cluster snapshots"`.

## Iteration 11: Authorized analyst graph and existing case workflow

**Depends on:** 10.

**Files:**
- Create: `src/fraud_buster/api/cluster_routes.py`, `src/fraud_buster/cases/cluster_cases.py`, `web/src/features/clusters/ClusterWorkspace.tsx`, `web/src/features/clusters/ClusterWorkspace.test.tsx`.
- Modify: `src/fraud_buster/api/app.py`, `src/fraud_buster/cases/service.py`, `src/fraud_buster/cases/commands.py`, `src/fraud_buster/cases/export_worker.py`, `web/src/App.tsx`, `web/src/features/cases/contracts.ts`, `web/src/features/cases/CaseWorkspace.tsx`.
- Create: `tests/integration/api/test_clusters.py`, `tests/integration/cases/test_cluster_cases.py`, `web/e2e/clusters.spec.ts`.

**Interfaces:**
- `register_clusters(app, auth)` registers authenticated GET `/v1/investigation-clusters`, GET `/v1/investigation-clusters/{snapshot_id}` and POST `/v1/cluster-cases`.
- Cluster case body: `cluster_snapshot_id`, `title`; require Idempotency-Key. `create_cluster_case(connection, actor: dict[str, object], key: str, body: dict[str, object]) -> dict[str, object]` returns the existing case envelope plus versioned `cluster_refs`.
- Preserve legacy signal-only case shapes/hashes; extend evidence-origin and approval-basis handling explicitly for cluster-backed and ML-only cases.

- [ ] **Step 1 — Write failing tests:** API tests reuse existing signed-principal/isolated-db conventions and construct cluster snapshots locally. `test_cluster_denies_unauthorized_member_or_hidden_count` refuses a partially authorized cluster without leaking names, counts or edges. `test_ml_only_cluster_creates_case_without_fake_signal_id` exercises the new evidence origin. `test_case_review_and_export_pin_old_cluster_after_rescore` uses distinct reviewer approval and material-change invalidation. UI/browser tests cover status explanations, time windows, full-versus-preview graph scope, member source evidence, reviewer flow and verified export with publisher provenance.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/api/test_clusters.py tests/integration/cases/test_cluster_cases.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Render actual observed connections with separate edge types, provisional/reviewed status, member-specific concerns and time/stability controls. Expose feature-similarity groups separately from observed relationship communities. Keep source/reference/model artifacts and whole cluster membership under scope authorization; deny the entire cluster when safe subset guarantees are absent. Reuse case events, role checks, second-review rules and optimistic concurrency. Update approval basis and exports to pin cluster/member evidence; preserve old signal-only case replay. A cluster-backed case must not fabricate signals to satisfy the old schema.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/api/test_clusters.py tests/integration/cases/test_cluster_cases.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_11.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: investigate authorized provider clusters in case workspace"`.

## Iteration 12: Orchestrated population campaign and substantive findings

**Depends on:** 1–11.

**Files:**
- Create: `src/fraud_buster/investigations/campaign.py`, `src/fraud_buster/pipelines/investigation_definitions.py`, `tests/integration/investigations/test_campaign.py`.
- Modify: `src/fraud_buster/cli.py` to add `investigate --config PATH --resume RUN_ID` (resume optional); preserve `build`.
- Create: `docs/runbooks/tryharder-investigation.md`, `docs/investigations/tryharder/README.md` and public findings/method/coverage summaries.

**Interfaces:**
- `run_investigation(config: dict[str, object], settings: dict[str, object], resume_run_id: str | None = None) -> dict[str, object]` produces stage `campaign`, `stage_manifests` and `findings`.
- Dagster assets invoke the stage interfaces above with verified predecessor IDs and deterministic run keys. The orchestrator separates stage execution success from achieved investigative outcomes.

- [ ] **Step 1 — Write failing tests:** Build a tiny complete campaign from local synthetic Parquet/reference manifests. `test_resume_does_not_duplicate_clusters_or_cases` retries after lost acknowledgement. `test_changed_reference_invalidates_descendant_models_and_clusters` prevents stale reuse. `test_failed_partition_never_yields_clean_campaign` exposes failed coverage. `test_no_credible_cluster_is_honest_goal_unmet` permits completed processing with identification_goal_achieved=False. `test_campaign_reports_requested_graph_and_score_coverage` exposes capped/blocked stages, not just successful packages.
- [ ] **Step 2 — Run RED:** `python -m pytest tests/integration/investigations/test_campaign.py -q`. Require a behavioral failure once imports/fixtures exist; an unrelated environment error is not RED evidence.
- [ ] **Step 3 — Implement:** Wire Dagster/CLI stage dependencies, checkpoint manifests, invalidation and report generation. Execute the actual external HHS sources with the frozen protocol, measure cold/warm resources and preserve full input accounting. Review 20 top candidates, 10 borderline and 10 evaluable controls or all available members of undersized strata, plus up to 10 cluster dossiers with two distinct reviewers. Reassess after review and export pinned results. Deliver at least one #77 potential-fraud dossier and target at least one credible multi-provider cluster; if evidence does not support them, leave identification_goal_achieved=False with exact data requests. Do not confuse a complete pipeline or known-case reconstruction with discovering new fraud. No automatic external referral.
- [ ] **Step 4 — Run GREEN and affected regressions:** `python -m pytest tests/integration/investigations/test_campaign.py -q` must pass. Record input hashes, actual results and any remaining blocked real-data capability in `docs/implementation/TRYHARDER_12.md`; test counts alone are insufficient.
- [ ] **Step 5 — Commit:** stage this iteration's implementation, tests and verification record, run `git diff --cached --check`, then `git commit -m "feat: execute auditable real data fraud investigations"`.

## Final local verification and outcome record

- [ ] Run `python -m pytest --cov=fraud_buster --cov-report=term-missing -q`; require >=80% overall coverage and no failed tests. Separately enforce >=80% branch and statement coverage for every new analytical module from the coverage JSON; a passing global aggregate alone does not establish module coverage.
- [ ] Run `npm --prefix web run coverage` and `npm --prefix web run build`; preserve existing per-file coverage gates. Run the existing browser suite plus the new cluster workflow against isolated state.
- [ ] Run real-data acceptance separately from fixtures. Record all four verified source baselines, HCPCS row reconciliation, every model/scoring/graph denominator, cold/warm resource measures, reviewer dispositions and actual findings. Do not claim Docker success from native tests.
- [ ] Re-run case/export replay after a changed model/reference and verify old evidence remains accessible and correct. Verify no private paths, hidden members or model binaries entered Git/API responses.
- [ ] Distinguish software completed, population search completed, models promoted, individual-lead goal achieved and cluster goal achieved. Missing evidence or a negative search cannot be converted into a fraud finding for issue closure.

## Review and execution handoff

These are draft execution documents, not an instruction to begin coding. Review the linked design and plans first. Native execution can implement the iterations in this session; subagent-driven execution adds a fresh implementer/reviewer for each task if explicitly chosen. Start with iterations 1–4 and review the first real deterministic results before investing in the ML/cluster promotion work.
