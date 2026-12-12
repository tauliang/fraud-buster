# Fraud Scout

Fraud Scout is an analyst tool for investigating possible waste, fraud, and abuse in HHS datasets. It combines verified source ingestion, explicit data-quality eligibility, reproducible detection, immutable evidence, and human case review.

Epic 01 adds tested identity/manifest contracts, validated runtime settings and a locked Python environment. See [local development](docs/implementation/LOCAL_DEVELOPMENT.md) to install and test it, or [the software architecture](docs/architecture/ARCHITECTURE.md) for the complete planned application.

## Run locally with Docker

From the repository root, start the complete local application:

```sh
docker compose up --build -d
```

Open [http://localhost:8080](http://localhost:8080) and choose the fictional analyst or reviewer. The stack initializes its catalog and private credentials, publishes fictional count leads and evidence, and runs query/export workers automatically. Docker with Compose v2 is the only host runtime needed; tested with 8 GiB allocated to Docker.

Use `docker compose up --build --wait --wait-timeout 300` to wait for readiness. Cold image builds include additional download time. Only the loopback web port is exposed; cases, publications and artifacts persist in named volumes through `docker compose down` and later startup.

Set `FRAUD_SCOUT_PORT=8181` to change the port without rebuilding. `docker compose down --volumes` is a **destructive reset** of the local store. The [local runbook](docs/runbooks/local-compose.md) covers the demo journey, status/logs, resource overrides, read-only external `HHS_DATA_ROOT`, recovery and authentication. The [shared deployment](deploy/compose.yaml) retains its HTTPS/OIDC and host-root controls. Its [optional analysis dispatcher](docs/runbooks/shared-analysis.md) connects accepted count-analysis requests to the private Dagster queue using reviewed operator mappings.

These are fictional investigation leads. Real-source qualification, monetary claims, model promotion and live probabilistic linkage have separate acceptance gates. See [Epic 19 verification](docs/implementation/EPIC19.md).

Epic 11 adds the React analyst workspace with pinned evidence, conflict-preserving case review and verified exports. See [browser development and acceptance](web/README.md) and [Epic 11 verification evidence](docs/implementation/EPIC11.md).

## Design documents

- [Implementation roadmap: 19 iterations](docs/plan/README.md): task interfaces, dependencies, acceptance tests and pilot milestones.

- [Detailed design specifications](docs/design/README.md): schemas, execution contracts, rules, API/case transactions, analyst experience, deployment and verification.

- [Software architecture](docs/architecture/ARCHITECTURE.md): components, storage, pipelines, information model, APIs, deployment and delivery stages.
- [Data pipeline contracts](docs/architecture/DATA_PIPELINES.md): assets, source versions, validation, recovery, temporal matching, publication and backfills.
- [Detection and analyst review](docs/architecture/DETECTION_AND_REVIEW.md): rule prerequisites, candidate/evidence contracts, case states and evaluation.
- [Open source tool decisions](docs/architecture/OPEN_SOURCE_TOOLS.md): recommended libraries, alternatives and adoption conditions.

## Recommended stack

Use Dagster for orchestration, DuckDB and Parquet for batch analytics, dbt Core with dbt-duckdb for SQL models/tests, PostgreSQL for application state, and FastAPI with React for the analyst workspace. Start with explainable rules, then evaluate PyOD/scikit-learn, NetworkX/Cytoscape.js and Splink when their data prerequisites are available. Optional Superset dashboards can complement the case application.

## HHS data baseline

The separate local HHS workspace contains all four catalog datasets: 325,508,388 rows and approximately 3.503 GB of verified source Parquet. [Pinned source manifest](docs/evidence/hhs-source-manifest.json), [initial review](docs/evidence/hhs-initial-review.md), and [investigation plan](docs/evidence/INVESTIGATION_PLAN.md) preserve the design's starting evidence.

Source files remain outside Git and should be accessed through a configurable data root. The initial ingestion adapter should register the existing verified files rather than download them again.

Current data-quality findings affect the architecture: placeholder drug codes dominate raw drug amounts; both spending files contain extreme payment values requiring reconciliation; many identifiers are missing; and the 2026 Medicare revocation snapshot cannot supply a complete historical Medicaid eligibility determination. The system therefore records eligibility and blocked analyses explicitly alongside reviewable results.

The first delivery slice is a verified source release, qualified count-based features, one explainable rule, frozen evidence, and an analyst-reviewed case. The local Docker profile now exposes this workflow with fictional data.

## Real-data investigation campaigns

The investigation pipeline qualifies the complete HCPCS source, builds count-based hypotheses and provider-role edges, trains supported service cohorts, and scores eligible observations in bounded batches. It retains resumable cohort checkpoints, separate similarity and observed-relationship graphs, frozen review selections, and independently verifiable evidence for the cluster workspace.

Follow the [investigation runbook](docs/runbooks/tryharder-investigation.md) to configure external raw, reference, build and artifact directories and run `fraud-scout investigate --config /absolute/path/to/campaign-input.json`. The input pins source checksums, reference dates, source commit and dependency locks. Execution has a persistent wall-clock allocation and supervised memory limits; a resume does not reset its budget. Keep the source checkout unchanged while a campaign is running.

Anomaly rankings prioritize review; they are not fraud probabilities. Unknown historical exclusions, ownership, clinical comparability, benchmark support and independent reviews stay explicit. No model is promoted and no provider is referred automatically. See the [real-source investigation record](docs/investigations/tryharder/README.md) and [December acceptance record](docs/implementation/1210_ACCEPTANCE.md) for measured results and remaining gates.

## Review standalone screening leads

The case workspace supports existing signal and cluster origins plus verified standalone provider dossiers. Analysts can discover authorized work, claim an unassigned case, set a reasoned priority, track records requests, attach provisional exhibits and record structured explanations and applicability checks. Imported screening leads begin open, unassigned and unreviewed. Requests record investigation work and send nothing; attachments do not automatically establish corroboration.

The trusted local importer admits the fixed 24-record December 11 screening selection from pinned original publisher data:

```sh
fraud-scout import-screen --config /absolute/private/intake.json --receipt /absolute/private/intake-receipt.json
fraud-scout review-demo --config /absolute/private/review-demo.json
```

Prepare an isolated migrated database/schema and external storage first. The [screening intake runbook](docs/runbooks/SCREENING_INTAKE.md) specifies the strict configuration, source verification and accepted/duplicate/failed accounting. The [actual-data demo runbook](docs/runbooks/REAL_DATA_DEMO.md) covers the separately enabled loopback launcher, worker lifecycle and recording reproduction. Keep publisher files, extracts, reports, CAS, credentials, configuration, receipts, exports and media outside Git. The existing Docker profile above continues to use fictional data.

Qualified independent review requires two distinct verified humans through an operator/IdP authority; aliases, expiry and missing attestations are checked server-side. Both first passes stay concealed until both are submitted. Follow the [identity and disclosure guide](docs/design/INDEPENDENT_REVIEW_AUTHORITY.md) for `FRAUD_SCOUT_PERSON_AUTHORITY_FILE` or a trusted adapter. Demonstration accounts are excluded from that authority and cannot qualify as genuine independent reviewers.

Exports freeze the accepted case, evidence and permissible review view into verified JSON with a complete original-row manifest and an inert readable HTML summary. Historical packets retain their accepted inputs and disclosure policy after later edits or review submissions. The [Epic 93 implementation record](docs/implementation/EPIC93.md) includes verified 24-lead admission/replay, final software checks and a recorded ten-minute actual-data walkthrough.

The actual-data profile uses historical 2018–2024 source aggregates, with 2024 preliminary. It labels workflow actions as demonstrations. Released lines and provisional context do not establish current billing, payer state, adjudication, service units, fraud or loss; missing models, qualified references and independent evidence remain explicit.

## Raw source data on disk

Keep downloaded datasets outside this checkout. Set `HHS_DATA_ROOT` to an
existing absolute directory containing the four publisher Parquet files:

```sh
export HHS_DATA_ROOT=/absolute/path/to/hhs/raw
.venv/bin/python scripts/qualify_sources.py --memory-mb 8192 --spill-mb 20480 --output pilot-results/full-source.json
```

Use `--raw-root /another/absolute/directory` to override the environment setting
for one qualification run. The application validates `HHS_DATA_ROOT` at startup;
Use `scripts/deploy_pilot.py` for Compose; it checks host mount separation and
uses `HHS_DATA_ROOT` to bind that external directory read-only. Missing,
relative or unsafe roots fail validation. Raw sources and generated reports are
ignored by Git and excluded from container build contexts. Only metadata,
checksums, code and documentation belong in the repository.

## Repository and package naming

The repository is [`tauliang/fraud-scout`](https://github.com/tauliang/fraud-scout). The Python distribution and command are `fraud-scout`, imports use `fraud_scout`, and application configuration uses the `FRAUD_SCOUT_` prefix. `HHS_DATA_ROOT` continues to select raw data outside the checkout. Update existing environment files and operator scripts to these names.

The default local Compose project is `fraud-scout-local`; it creates its own named volumes. Existing deployments retain their previous volumes and credentials. Follow the [backup and restore runbook](docs/runbooks/deployment.md#backup-and-isolated-restore) before moving an existing catalog or immutable evidence store into the renamed deployment; changing a project name does not migrate data.
