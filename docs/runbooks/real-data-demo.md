# Real HHS data demo

Use this profile to reproduce the G0463 review with historical Medicaid counts. The [24-case intake](REAL_DATA_DEMO.md), [97530 and 97110 comparison](../playbook/demo/Fraud-Intelligence-III.md) and [OIG replay](../automation/demo/oig-deep-dive/README.md) run separately.

[Watch the five-minute G0463 review](../demo/Fraud-Buster.mp4) · [Transcript and replay guide](../demo/README.md) · [Validation record](../evidence/real-data-demo-validation.md)

The video masks provider identifiers. The running application and downloaded case files can contain those identifiers. Keep raw data, case files and browser captures outside Git.

## Start

Use a clean Git checkout, Docker Compose v2 and the four original [Parquet downloads](../evidence/hhs-source-manifest.json). Select a Docker engine that can mount the source directory. Run these commands from the repository root.

The example uses project `fraud-buster-real-demo` and port `8181`. Keep them separate from the fictional demo (`fraud-buster-local` on `8080`). If you choose another project, replace the name in **every** command, including logs and stop. If you change the port, use it in the browser and on restart.

```sh
export HHS_DATA_ROOT=/absolute/path/to/HHS-Open-Data/raw
COMPOSE_PROJECT_NAME=fraud-buster-real-demo FRAUD_BUSTER_PORT=8181 ./scripts/run-real-demo.sh
```

Open <http://127.0.0.1:8181>. Choose **Explore HHS data as analyst**. Under **Leads**, inspect G0463 through November 2024. Both roles are simulated. Keep this service on loopback.

Allow several minutes for the first build and scan. The launcher mounts the directory read-only, verifies all four files against their SHA-256, size and row count, then screens only the Medicaid procedure file. It publishes one count snapshot and starts the query and export worker. If files are missing or changed, the scan exceeds its budget or no lead qualifies, check the bootstrap logs.

```sh
docker compose -p fraud-buster-real-demo -f compose.yaml logs bootstrap
```

## What is real, and how it was selected

The inventory covers 325,508,388 source rows across four files. The screen draws claim-line counts from the Medicaid procedure (HCPCS) file, which contains 238,015,729 rows. The other files contain 21,515,000 drug spending cells, 65,970,112 enrollment segments and 7,547 Medicare revocations. The public aggregates cannot identify individual visits or patients.

The checked-in `config/demo/real-hhs.json` declares the screening method and budgets. It selects the first 4,096 lexicographically sorted valid billing-NPI/HCPCS pairs occurring in original row group 1 (zero-based), then reads **all** original cells for those pairs in March–November 2024. The scan has a 100,000-cell cap and fails rather than silently truncating. Existing quality rules exclude unusable counts, identities and duplicate grains from scoring while retaining their original cells in the cohort and quality ledger.

The profile chooses up to four lexicographically first pairs that trigger the unchanged R001 rule and four evaluable, unflagged controls. It was selected after exploratory screening of the downloaded file, including historical windows. The December window in the initial smaller pool had no leads. This is an intentionally signal-enriched demonstration, not a random sample, population-wide assessment or estimate of fraud prevalence. The report records the actual screened and retained populations.

R001 requires six observed baseline months followed by three observed months with at least 100 released lines each and counts strictly above four times the baseline median. Missing months remain unknown. The retained Parquet projection preserves every original column and value for the chosen pairs and period. Its immutable origin manifest maps each projection row to the full publisher artifact hash, original row group, within-group row and physical ordinal. Evidence replay checks the complete projection using the existing publication gate. The origin artifact is pinned in the run configuration and retained with the snapshot and each bundle. Verified case exports include its publisher hashes and coordinate map as `source_references[].publisher_provenance`. Source integrity is checked again after extraction.

The public `/v1/demo/config` response exposes source titles, releases, hashes and measured cohort counts without host paths. The complete origin map and report live in the project's artifact volume. Each publication records the checked-out code commit and dependency lock hash. Readiness checks immutable artifacts and source file metadata. A bootstrap restart rehashes all four files.

## Ten-minute walkthrough

Use this longer practice session to repeat the G0463 steps from the [five-minute overview](../demo/README.md) in the local application. The therapy and OIG scenes have their own replay guides.

1. **0:00–1:30 — Scope and health.** Sign in as analyst. Read the real-data banner and source inventory. Open **Data health** and check which cells qualify and where observations are missing.
2. **1:30–4:00 — A count lead.** Open Leads and inspect a provider/procedure window. Read the six-month baseline and three scoring months. Explain the strict rule and legitimate explanations such as service expansion or billing changes. Keep the cause open until supporting records resolve it.
3. **4:00–5:30 — Evidence.** Show source preview, original released fields and physical locators. Run View contributing rows and refresh until complete. These are real publisher cells, with an origin map to the downloaded file.
4. **5:30–8:00 — Investigation.** Create a case and record observations, possible explanations and a draft request. Triage, start review and request a second review. Sign out and choose **Explore HHS data as reviewer** to approve readiness for follow-up. Switching roles cannot qualify as [independent human review](analyst-workflow.md#4-route-the-right-review).
5. **8:00–9:00 — Reproducibility.** Return as analyst, open the case and request a pinned export. Refresh and download its verified evidence package.
6. **9:00–10:00 — Practical value and limits.** Compare the eight retained pairs in the banner with the four flagged pairs in **Leads**. The four unflagged controls contribute to the cohort totals. The selected examples cannot establish fraud or estimate losses.

The launcher verifies the enrollment, drug spending and Medicare revocation files for the source inventory. It draws no conclusions about drug products, payment amounts or cross-program eligibility. A Medicare revocation alone cannot establish Medicaid ineligibility. Link proposals, product graphs, inferred identities and R002 results remain unavailable in this profile.

## Stop or restart

Use the same Docker context and project name as at startup. The base file lists all services, so logs and stop only need that file and the explicit project name. Stopping preserves the database, notes and evidence volumes.

```sh
docker compose -p fraud-buster-real-demo -f compose.yaml stop
```

To resume, repeat the [startup commands](#start) with the same source directory, project and port. The launcher verifies the saved receipt and reuses the snapshot and cases. Changes to policy or source files require a new project or an explicit upgrade.

## Native acceptance test when Docker is unavailable

The opt-in acceptance harness uses the production API and query/export worker with an isolated PostgreSQL schema and the real files. It requires the project's Python environment, PostgreSQL binaries (`initdb`, `pg_ctl`) and web dependencies. Free ports 8181 and 8182 before starting this alternative.

Start the API in one terminal from the repository root.

```sh
export PATH="$PWD/.venv/bin:/path/to/postgresql/bin:$PATH"
export HHS_DATA_ROOT=/absolute/path/to/HHS-Open-Data/raw
DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false python -m pytest tests/integration/browser/serve_real.py -q -s
```

Start the web server in a second terminal from the repository root.

```sh
FRAUD_BUSTER_API_PROXY=http://127.0.0.1:8182 npm --prefix web run dev -- --port 8181 --strictPort
```

Run the browser acceptance test in a third terminal from `web`.

```sh
npx playwright test --config playwright.real.config.ts
```

Press Ctrl-C in both server terminals when finished. The test harness uses temporary case storage. Use the Compose profile for a persistent local demo.
