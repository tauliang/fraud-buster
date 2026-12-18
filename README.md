# Fraud Scout

**Which changes in Medicaid billing deserve a closer look, and what evidence would resolve them?** Fraud Scout helps program integrity analysts trace unusual billing patterns to the public HHS records behind them, test alternative explanations and document what to request next.

[Read the executive brief](docs/EXECUTIVE_BRIEF.md) · [Watch the 10-minute case review](https://github.com/tauliang/fraud-scout/pull/94#case-worklist-demo) · [Run a fictional case locally](#try-the-workflow) · [Browse the documentation](docs/README.md)

## One lead an analyst can check

For one billing provider, the median monthly count of released claim lines for service code **T1021** was **13,921.5** over six months. Every month from March through May 2022 exceeded six times that baseline. The lowest of the three months had **85,687** released claim lines.

![For T1021, monthly counts ranged from 12,269 to 15,616 over the six baseline months, then reached 85,687, 99,371 and 95,899. Each exceeded the screening threshold of 55,686.](docs/evidence/t1021-growth.svg)

**The next question** is whether the provider changed how it reported units or delivered services. An analyst can check the original rows, record competing explanations, request the applicable billing rules and adjudicated records, and export the unresolved case for follow-up. The public counts alone cannot establish visits, hours of care, improper payments or fraud. [See the calculation and limits](docs/EXECUTIVE_BRIEF.md#how-to-read-the-example).

## What the demonstration establishes

| Evidence | Result | How to interpret it |
| --- | ---: | --- |
| [Public Medicaid procedure-code file](docs/investigations/tryharder/README.md#verified-population) | 238,015,729 rows | Historical aggregates from 2018–2024. The screen treats preliminary 2024 data separately. |
| [Sustained growth in 2018–2023](docs/implementation/1210_ACCEPTANCE.md#real-source-execution) | 73,466 windows | A billing identifier can appear in several nine-month windows. There were 16,324 distinct billing identifiers. |
| [Cases checked against the original data](docs/implementation/EPIC93.md#verification-status) | 24 of 24 | Two rankings selected examples for the walkthrough. Repeating the import preserved the cases and their history. |

**Proposed next step** — sponsor a controlled retrospective evaluation. No independent human review rounds have been completed for the demonstration cases. The sample cannot establish a detection rate, financial loss or savings. The [separate network analysis](docs/implementation/1210_ACCEPTANCE.md#current-full-data-attempt) stopped at its graph limit. No fraud ring has been established. Fraud Scout is an independent project. No HHS or CMS endorsement is implied.

## Watch a case review

The [recording in PR #94](https://github.com/tauliang/fraud-scout/pull/94#case-worklist-demo) uses real historical HHS data and simulated analyst actions. Repository access is required. The current demo opens directly on **All authorized cases**.

| Time | What to look for |
| --- | --- |
| 00:50 | Trace the first billing change to the underlying monthly counts. |
| 04:05 | See exactly which records the analyst would need. A draft request sends nothing. |
| 06:10 | Review the T1021 example and the limits of a same-code comparison. |
| 07:25 | See why switching demo accounts cannot satisfy independent review. |
| 09:00 | Export a fixed copy of the evidence, decisions and outstanding questions. |

## Try the workflow

Docker with Compose v2 is the only host requirement for the **fictional** demo. The tested configuration uses 8 GiB of Docker memory. From the repository root, run

```sh
docker compose up --build --wait --wait-timeout 300
```

Open [localhost:8080](http://localhost:8080). Choose **Try fictional analyst**, open the R001 lead ending in September 2018, inspect the source preview and create a case. Follow the [local walkthrough](docs/runbooks/local-compose.md#follow-a-fictional-lead) for review and export.

Use `docker compose down` to stop. Named volumes retain your work. Set `FRAUD_SCOUT_PORT=8181` before startup to change the port. The [operations guide](docs/runbooks/local-compose.md) covers cold starts, readiness, logs and recovery.

**For the historical HHS demo**, operators need the original publisher file, frozen screening inputs and a separate local database. Follow the [intake guide](docs/runbooks/SCREENING_INTAKE.md) and [launch instructions](docs/runbooks/REAL_DATA_DEMO.md). The public source files alone are insufficient to recreate the 24-case intake.

## Verify the Fraud Playbook

The [Fraud Playbook runbook](docs/playbook/README.md) walks through a synthetic example and an optional replay of the saved Medicaid screen. The replay groups **73,466 overlapping windows into 37,694 episodes**. It also shows why turnover alone is a weak reason to escalate a lead. The alternate ranking awaits independent review and the drafting trial is disabled by default.

## Build and verify

- [Python setup and tests](docs/implementation/LOCAL_DEVELOPMENT.md) · [React workspace and browser tests](web/README.md) · [Automated checks](https://github.com/tauliang/fraud-scout/actions/workflows/ci.yml)
- [Architecture](docs/architecture/ARCHITECTURE.md) · [Data pipelines](docs/architecture/DATA_PIPELINES.md) · [Detection and review](docs/architecture/DETECTION_AND_REVIEW.md) · [Review safeguards](docs/design/INDEPENDENT_REVIEW_AUTHORITY.md)
- [Implementation history](docs/plan/README.md) · [Real-data investigation](docs/runbooks/tryharder-investigation.md) · [Pilot evaluation](docs/runbooks/pilot.md)

### Keep source data outside Git

Use an existing absolute path for `HHS_DATA_ROOT`. To verify all four [pinned publisher files](docs/evidence/hhs-source-manifest.json) after installing the Python environment, run

```sh
export HHS_DATA_ROOT=/absolute/path/to/hhs/raw
.venv/bin/python scripts/qualify_sources.py --memory-mb 8192 --spill-mb 20480 --output pilot-results/full-source.json
```

Use `--raw-root` for a single override. Keep extracts, private configuration, receipts, case exports and recordings out of Git and container builds. Point shared deployments at the external data root through `scripts/deploy_pilot.py` for a read-only mount. See [deployment and restore](docs/runbooks/deployment.md) before moving a catalog or evidence store.

The CLI and distribution use `fraud-scout`, Python imports use `fraud_scout` and settings use `FRAUD_SCOUT_` alongside `HHS_DATA_ROOT`. The default local Compose project is `fraud-scout-local`. Changing the project name leaves existing volumes and credentials in place.
