# Fraud Buster

**Which changes in Medicaid billing deserve a closer look, and what evidence would resolve them?** Fraud Buster helps program integrity analysts trace unusual billing patterns to the public HHS records behind them, test alternative explanations and document what to request next.

[Executive brief](docs/EXECUTIVE_BRIEF.md) · [Six-page decision memo](docs/SIX_PAGER.pdf) · [Analyst workflow](docs/runbooks/analyst-workflow.md) · [Run a fictional case locally](#try-the-workflow) · [Browse the documentation](docs/README.md)

## Watch a case review

These demos use historical HHS Medicaid data and simulated analyst actions. You can watch them without running Fraud Buster.

| Demo | Length | What you'll see |
| --- | ---: | --- |
| [OIG Deep Dive](docs/automation/demo/oig-deep-dive/OIG-Deep-Dive.mp4) | 3:21 | Follow 11 masked leads from source verification to human review. Compare repeated dental counts with an account eligibility conflict, test alternative explanations and inspect unsent requests. [Transcript, captions and replay](docs/automation/demo/oig-deep-dive/README.md) |
| [Exception-driven investigation](docs/automation/demo/Exception-Driven.mp4) | 3:21 | See how the [masked 97530 and 97110 replay](docs/automation/demo/README.md) prepares evidence and unsent requests, flags missing support and preserves human decisions. Separate simulations cover corrections, duplicate review and disagreement. |
| [Fraud Intelligence III](docs/playbook/demo/Fraud-Intelligence-III.mp4) | 6:11 | Discover 97110 from the 97530 lead. Check why 5,315 of 5,363 lines lack servicing IDs, compare other billers and prepare an unsent request for both codes. [Transcript and verification](docs/playbook/demo/Fraud-Intelligence-III.md) · [Captions](docs/playbook/demo/Fraud-Intelligence-III.vtt) |
| [97530 Deep Dive](docs/playbook/demo/97530-Deep-Dive.mp4) | 7:38 | See why the real Medicaid lead remains open. Compare a reporting correction with an independently checked billing error in separate simulations. [Transcript and verification](docs/playbook/demo/97530-Deep-Dive.md) · [Captions](docs/playbook/demo/97530-Deep-Dive.vtt) |
| [Fraud Playbook II](docs/playbook/demo/Case-Worklist-Demo_20261219.mp4) | 6:17 | Trace a billing surge that coincided with missing servicing IDs, inspect a lead the 6× rule would drop and follow the evidence through independent review. [Chapters and transcript](docs/playbook/demo/Case-Worklist-Demo_20261219.md) |
| [Fraud Playbook](docs/playbook/demo/Case-Worklist-Demo_20261218.mp4) | 5:13 | See [what the Playbook adds](#what-the-fraud-playbook-adds). Investigators can review overlapping alerts together, compare peers and check for missing provider IDs. |
| [Original case worklist](https://github.com/tauliang/fraud-buster/pull/94#case-worklist-demo) | 10 min | Open a case, trace the monthly counts, draft a records request and export the evidence and outstanding questions. |

[Explore the five flagged windows offline](docs/playbook/demo/Case-Worklist-Demo_20261218.html) · [Read the transcript and evidence](docs/playbook/demo/README.md) · [Find a scene in the original demo](#original-case-worklist-chapters)

On GitHub, choose **Download raw file** on the MP4 or HTML page. Open the HTML in a browser and select **Explore data**. Raise the threshold from 4× to 6× to see why the May T1021 alert still qualifies while June falls below the threshold.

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

**Proposed next step** — sponsor a controlled retrospective evaluation. No independent human review rounds have been completed for the demonstration cases. The sample cannot establish a detection rate, financial loss or savings. The [original network analysis](docs/implementation/1210_ACCEPTANCE.md#current-full-data-attempt) stopped at its graph limit. A [separate replay](docs/intelligence/NETWORK.md) processed the blocked 10,335-node neighborhood. The broader campaign remains incomplete. No evidence links that neighborhood to the 97530 case or establishes a fraud ring. Fraud Buster is an independent project. No HHS or CMS endorsement is implied.

## What the Fraud Playbook adds

The May and June 2022 alerts for the T1021 biller above share eight of nine months. The Playbook groups them into one episode and keeps both calculations available. Across the [2018–2023 replay](docs/playbook/replay.json), **73,466 flagged windows became 37,694 episodes**. That gives investigators **48.7% fewer timeline entries** while preserving every flag.

| Time | Investigator's question | What the new view shows |
| --- | --- | --- |
| 01:33 | Did other billers see the same jump? | For the same code and dates, none of 87 billers with complete histories exceeded four times their own median in all three months. The view counts 98 incomplete histories separately. |
| 01:57 | Can I verify the calculation? | The first T1021 window covers 139 source cells. An analyst can locate the first row in the HHS file and draft a request for the billing rules in effect before and after the jump. |
| 02:29 | Does a 100% share mean one provider delivered all the care? | In the J0131 example, one cell holds all 227 lines for March 2023. None has a usable servicing provider ID, so the app shows provider concentration as unavailable. |
| 03:07 | Should a change in servicing providers raise a lead's priority? | Across 6,264 eligible episodes, complete turnover occurred 42 times during the baseline and 16 times when billing surged. That finding gives little reason to raise priority on turnover alone. |
| 04:13 | Can reviewers reach their own conclusions? | Both reviewers see the same counts. The app hides how the case was selected and keeps each opinion private until both reviewers submit. |

The [review study](docs/playbook/REVIEW.md) will compare independently supported concerns per investigator-hour. No investigator pairs have completed the study, so time savings and detection gains remain unmeasured.

## Original case worklist chapters

The [original recording in PR #94](https://github.com/tauliang/fraud-buster/pull/94#case-worklist-demo) requires repository access. The [24-case historical demonstration](docs/runbooks/REAL_DATA_DEMO.md#browser-walkthrough-and-recording) opens on **All authorized cases**. In the fictional demo, start on **Leads** or choose **Cases** to see **Assigned to me**.

| Time | What to look for |
| --- | --- |
| 00:50 | Trace the first billing change to the underlying monthly counts. |
| 04:05 | See exactly which records the analyst would need. A draft request sends nothing. |
| 06:10 | Review the T1021 example and the limits of a same-code comparison. |
| 07:25 | See why switching demo accounts cannot satisfy independent review. |
| 09:00 | Export a fixed copy of the evidence, decisions and outstanding questions. |

## Try the workflow

If you already have saved cases, [check your existing volumes and evidence paths](docs/runbooks/upgrade.md) before starting the renamed stack.

Docker with Compose v2 is the only host requirement for the **fictional** demo. The tested configuration uses 8 GiB of Docker memory. From the repository root, run

```sh
docker compose up --build --wait --wait-timeout 300
```

Open [localhost:8080](http://localhost:8080). Choose **Try fictional analyst**, open the R001 lead ending in September 2018, inspect the source preview and create a case. Follow the [local walkthrough](docs/runbooks/local-compose.md#follow-a-fictional-lead) for review and export.

Use `docker compose down` to stop. Named volumes retain your work. Set `FRAUD_BUSTER_PORT=8181` before startup to change the port. The [operations guide](docs/runbooks/local-compose.md) covers cold starts, readiness, logs and recovery.

**For the historical HHS demo**, operators need the original publisher file, frozen screening inputs and a separate local database. Follow the [intake guide](docs/runbooks/SCREENING_INTAKE.md) and [launch instructions](docs/runbooks/REAL_DATA_DEMO.md). The public source files alone are insufficient to recreate the 24-case intake.

## Verify the Fraud Playbook

[Fraud Playbook II](docs/playbook/README.md#fraud-playbook-ii) adds monthly servicing ID coverage, threshold comparisons and dated follow-up evidence. In the historical Medicaid replay, a 6× threshold would drop 21,167 of 37,694 original episodes. The [blinded review study](docs/playbook/THRESHOLD_STUDY.md) checks whether those lost leads include independently supported concerns. Until investigators can measure that tradeoff, the live rule stays at 4× and the optional alert assistant stays off.

The [Fraud Playbook runbook](docs/playbook/README.md) walks through a synthetic example and an optional replay of the saved Medicaid screen. It explains why a change in servicing providers alone offers little reason to escalate a lead. The alternate ranking awaits independent review and the drafting trial is disabled by default.

## Build and verify

- [Python setup and tests](docs/implementation/LOCAL_DEVELOPMENT.md) · [React workspace and browser tests](web/README.md) · [Automated checks](https://github.com/tauliang/fraud-buster/actions/workflows/ci.yml)
- [Architecture](docs/architecture/ARCHITECTURE.md) · [Data pipelines](docs/architecture/DATA_PIPELINES.md) · [Detection and review](docs/architecture/DETECTION_AND_REVIEW.md) · [Review safeguards](docs/design/INDEPENDENT_REVIEW_AUTHORITY.md)
- [Implementation history](docs/plan/README.md) · [Real-data investigation](docs/runbooks/tryharder-investigation.md) · [Pilot evaluation](docs/runbooks/pilot.md)

### Keep source data outside Git

Use an existing absolute path for `HHS_DATA_ROOT`. To verify all four [pinned publisher files](docs/evidence/hhs-source-manifest.json) after installing the Python environment, run

```sh
export HHS_DATA_ROOT=/absolute/path/to/hhs/raw
.venv/bin/python scripts/qualify_sources.py --memory-mb 8192 --spill-mb 20480 --output pilot-results/full-source.json
```

Use `--raw-root` for a single override. Keep extracts, private configuration, receipts, case exports and private review recordings out of Git and container builds. Point shared deployments at the external data root through `scripts/deploy_pilot.py` for a read-only mount. See [deployment and restore](docs/runbooks/deployment.md) before moving a catalog or evidence store.

The CLI and distribution use `fraud-buster`, Python imports use `fraud_buster` and settings use `FRAUD_BUSTER_` alongside `HHS_DATA_ROOT`. The default local Compose project is `fraud-buster-local`. Changing the project name leaves existing volumes and credentials in place.
