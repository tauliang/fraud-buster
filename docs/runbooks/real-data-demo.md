# Real HHS data demo

This profile runs the existing Fraud Scout analyst workflow against unchanged cells extracted from downloaded HHS public data. It is separate from the default fictional demo, with its own Docker project, database, artifact volume and port.

## Start

Requirements: Git, Docker Compose v2 and the four original Parquet downloads listed in `docs/evidence/hhs-source-manifest.json`. No host Python installation is needed. On macOS use a Docker engine that can mount the directory, for example Docker Desktop.

```sh
export HHS_DATA_ROOT=/absolute/path/to/HHS-Open-Data/raw
# If using Docker Desktop with multiple configured engines:
export DOCKER_CONTEXT=desktop-linux
./scripts/run-real-demo.sh
```

Open <http://127.0.0.1:8181>. Choose **Explore HHS data as analyst**. The launcher requires a clean Git checkout and records its commit in the immutable report. Override `FRAUD_SCOUT_PORT` or `COMPOSE_PROJECT_NAME` if needed. Keep the project name different from the fictional demo. This is a loopback-only local demonstration with server-defined identities; it is unsuitable for shared hosting.

The source directory is mounted read-only. Nothing downloads automatically, no source files are changed, and raw or extracted Parquet data are not committed to Git. Initial bootstrap verifies all four complete files against their recorded SHA-256, size and row count. It scans the HCPCS file, publishes one verified count snapshot and starts the query/export worker. Allow several minutes for the first build and scan. Bootstrap fails if required files are missing, changed, over budget, or produce no qualifying leads. Inspect failures with the same Compose files and project name:

```sh
export COMPOSE_PROJECT_NAME=fraud-scout-real-demo
export FRAUD_SCOUT_BUILD_COMMIT=$(git rev-parse HEAD)
docker compose -f compose.yaml -f deploy/compose.raw.yaml -f deploy/compose.real-demo.yaml logs bootstrap
```

## What is real, and how it was selected

The inventory contains 325,508,388 source rows: 238,015,729 HCPCS spending cells, 21,515,000 NDC spending cells, 65,970,112 enrollment segments and 7,547 Medicare revocations. These are publisher aggregates and contextual records, not individual claims or patients.

The checked-in `config/demo/real-hhs.json` declares the screening method and budgets. It selects the first 4,096 lexicographically sorted valid billing-NPI/HCPCS pairs occurring in original row group 1 (zero-based), then reads **all** original cells for those pairs in March–November 2024. The scan has a 100,000-cell cap and fails rather than silently truncating. Existing quality rules exclude unusable counts, identities and duplicate grains from scoring while retaining their original cells in the cohort and quality ledger.

The profile chooses up to four lexicographically first pairs that trigger the unchanged R001 rule and four evaluable, unflagged controls. It was selected after exploratory screening of the downloaded file, including historical windows. The December window in the initial smaller pool had no leads. This is an intentionally signal-enriched demonstration, not a random sample, population-wide assessment or estimate of fraud prevalence. The report records the actual screened and retained populations.

R001 requires six observed baseline months followed by three observed months with at least 100 released lines each and counts strictly above four times the baseline median. Missing months remain unknown. The retained Parquet projection preserves every original column and value for the chosen pairs and period. Its immutable origin manifest maps each projection row to the full publisher artifact hash, original row group, within-group row and physical ordinal. Evidence replay checks the complete projection using the existing publication gate. The origin artifact is pinned in the run configuration and retained with the snapshot and each bundle. Verified case exports include its publisher hashes and coordinate map as `source_references[].publisher_provenance`. Source integrity is checked again after extraction.

The public `/v1/demo/config` response exposes source titles, releases, hashes and measured cohort counts without host paths. The complete origin map and report live in the project's artifact volume. Each publication records the checked-out code commit and dependency lock hash. Readiness checks immutable artifacts and source file metadata; a bootstrap restart rehashes the full sources.

## Ten-minute walkthrough

1. **0:00–1:30 — Scope and health.** Sign in as analyst. Read the real-data banner and source inventory. Open Data health; explain selected/excluded cells and missing observations.
2. **1:30–4:00 — A count lead.** Open Leads and inspect a provider/procedure window. Read the six-month baseline and three scoring months. Explain the strict rule and legitimate explanations such as service expansion or billing changes. A lead is a request for investigation, not a fraud conclusion.
3. **4:00–5:30 — Evidence.** Show source preview, original released fields and physical locators. Run View contributing rows and refresh until complete. These are real publisher cells, with an origin map to the downloaded file.
4. **5:30–8:00 — Investigation.** Create a case with the signal. Record observations, alternative explanations and requests for supporting records. Triage, start review, and request second review. Use a distinct reviewer sign-in to approve readiness.
5. **8:00–9:00 — Reproducibility.** Return as analyst, open the case and request a pinned export. Refresh and download its verified evidence package.
6. **9:00–10:00 — Practical value and limits.** Explain how count triage, reproducible evidence and independent review focus investigative work. Show the unflagged controls and selected-population caveat. The demo estimates neither losses nor confirmed fraud.

Enrollment, NDC and Medicare revocation files are verified inventory, not fabricated cross-source findings. NDC product semantics and monetary amounts are unqualified. Medicare revocation does not establish Medicaid ineligibility, and later actions cannot establish earlier payment violations. No link proposal, product graph, inferred identity or R002 result is manufactured for this profile. The existing navigation can report those capabilities as unavailable.

## Stop or restart

Use the same environment variables and Compose files. Restart is idempotent: a valid existing receipt is verified, without duplicating snapshots or cases. Policy/source changes require a new project or an explicit operator-managed upgrade; they never silently replace the publication.

```sh
docker compose -f compose.yaml -f deploy/compose.raw.yaml -f deploy/compose.real-demo.yaml stop
# To resume:
./scripts/run-real-demo.sh
```

Do not remove the project's volumes if investigation notes or evidence need to be preserved. The default fictional project is unaffected by operations on this separate project.

## Native acceptance test when Docker is unavailable

The opt-in acceptance harness uses the production API and query/export worker with an isolated PostgreSQL schema and the real files. It installs no synthetic endpoints or observations. This tests app behavior, not container deployment. It requires the project's Python environment, PostgreSQL binaries (`initdb`, `pg_ctl`) and web dependencies.

In one terminal, from the repository root:

```sh
export PATH="$PWD/.venv/bin:/path/to/postgresql/bin:$PATH"
export HHS_DATA_ROOT=/absolute/path/to/HHS-Open-Data/raw
DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false python -m pytest tests/integration/browser/serve_real.py -q -s
```

In a second terminal:

```sh
FRAUD_SCOUT_API_PROXY=http://127.0.0.1:8182 npm --prefix web run dev -- --port 8181 --strictPort
```

Then run the browser acceptance test from `web`:

```sh
npx playwright test --config playwright.real.config.ts
```

The harness uses temporary case/evidence storage. Stop it with Ctrl-C when finished; its isolated schema and PostgreSQL instance are removed. Use the Compose profile for a persistent local demo.
