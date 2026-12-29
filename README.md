# Fraud Buster

Fraud Buster helps program integrity analysts investigate unusual Medicaid billing. Analysts can trace an alert to the original HHS data, test competing explanations and prepare a records request.

**[Watch the five-minute demo on YouTube](https://www.youtube.com/watch?v=R3cUwuzXJFM)** · [Download MP4](docs/demo/Fraud-Buster.mp4) · [Transcript](docs/demo/Transcript.md) · [Captions](docs/demo/Fraud-Buster.vtt) · [Reproduce the G0463 review](docs/demo/README.md)

[Executive brief](docs/EXECUTIVE_BRIEF.md) · [Six-page decision memo](docs/SIX_PAGER.pdf) · [Analyst workflow](docs/runbooks/analyst-workflow.md) · [Run locally](#try-the-workflow) · [Documentation](docs/README.md)

## What did Fraud Buster find?

**Fraud Buster flagged sustained billing increases, missing servicing IDs and unusual dental counts.** These leads warrant follow-up. The public data alone cannot establish fraud, improper payments or losses.

| Investigation | What stood out | What to check next |
| --- | --- | --- |
| [G0463 billing increase](docs/demo/README.md#reproduce-the-count-check) | One account reported **4,444 lines in September 2024**, 12.08× its March–August median of 368. The count rose to 5,380 in October, then fell to 3,055 in November. | Did a new site open or did several sites start billing through one account? Check dated rosters and original claims. |
| [Therapy codes 97530 and 97110](docs/playbook/demo/Fraud-Intelligence-III.md) | Billing rose for both codes on one account. From December 2022 through February 2023, **5,315 of 5,363 lines** lacked a servicing identifier. The cause remains unknown. | Compare original submissions with the published file. Use treatment records to check who provided care and whether the units were supported. |
| [Office of Inspector General (OIG) exclusions](docs/automation/demo/oig-deep-dive/Acceptance.md) | For dental lead O06, **16 of 21 rows** showed exactly twice as many lines as beneficiaries. None of 697 comparable providers had more than two such rows. | Check identity and eligibility on the service dates. Trace original lines through corrections and data joins to see if a reporting process duplicated them. |

### What the demonstration establishes

The screen counts billing patterns, while the worklist counts cases. One account can trigger multiple alerts.

| Scope | Recorded result | Interpretation |
| --- | --- | --- |
| [HHS procedure file](docs/investigations/tryharder/README.md#verified-population) | 238,015,729 rows from 2018–2024 | The historical screen treats preliminary 2024 data separately. |
| [2018–2023 growth screen](docs/implementation/1210_ACCEPTANCE.md#real-source-execution) | 73,466 flagged windows across 16,324 billing identifiers | Grouping overlapping alerts produced [37,694 episodes](docs/playbook/replay.json), 48.7% fewer timeline entries. Every flag remains available. |
| [Historical case worklist](docs/implementation/EPIC93.md#verification-status) | 24 of 24 calculations checked against publisher rows | Two rankings selected these examples. Repeating the import preserved the cases and history. |
| [G0463 demonstration](docs/evidence/real-data-demo-validation.md) | 4,096 billing account and procedure pairs screened, 227 rows retained for eight pairs | The sample deliberately includes four flagged pairs and four unflagged controls. Only the four flagged pairs appear in **Leads**. |
| [Separate OIG replay](docs/automation/demo/oig-deep-dive/Acceptance.md#what-the-replay-established) | 11 leads across 573 distinct rows and 108,151 published lines, including 6,697 preliminary lines | The replay matches identifiers in complete months after an exclusion date. A match alone cannot establish identity, ineligibility or payment. |

## How does an analyst investigate a lead?

1. **Check the alert.** The R001 growth rule needs nine consecutive months of data. Each of the last three must exceed four times the first six months’ median and contain at least 100 released lines. The rule treats missing months as unknown.
2. **Trace the counts.** For G0463, the threshold was 1,472 lines. **Show source preview** displays up to 100 rows. **View contributing rows** returns all 142 rows behind this alert.
3. **Test another explanation.** Check for related cases before creating one. Record the observation and interpretation separately. Draft a request for the records that would distinguish a billing change from a reporting error.
4. **Hand off the case.** A second reviewer checks the evidence and the analyst’s rationale. The export preserves the case version, source references and decisions. Demo sign-ins simulate readiness approval. [Independent review](docs/design/INDEPENDENT_REVIEW_AUTHORITY.md) requires verified people who submit their initial opinions separately.

The [exception-driven workflow](docs/automation/demo/README.md) groups related signals, prepares evidence and flags missing records for investigators. Draft requests stay in the workspace. The demonstrations send no requests or referrals and make no payment changes.

## What evidence would confirm or resolve a concern?

An investigator needs to reconcile the published counts with authorized records. For a sample of services, compare the billing and servicing identities, service dates, locations, units and documentation. Follow each claim through corrections, reversals and final payment. Record what remains unavailable and keep unresolved questions open.

In the therapy case, a reporting defect could explain the missing IDs while leaving the increase in service volume unexplained. The [two-code investigation guide](docs/intelligence/BRIEF.md) tracks those questions separately. The [OIG walkthrough](docs/automation/demo/oig-deep-dive/README.md) shows why a dental reporting pattern and an account eligibility question require different records.

## How could HHS or CMS evaluate the platform?

Run a controlled [retrospective evaluation](docs/EXECUTIVE_BRIEF.md#how-to-decide-whether-to-proceed) with 20–30 fresh flagged leads, unflagged controls and examples near the threshold. Exclude the curated demonstrations. Have two investigators work independently, then compare review time, initial agreement, supported concerns and unresolved cases against the current process.

No investigator pair has completed an independent review of the demonstration cases. Detection gains, time savings and financial impact remain unmeasured. The [pilot scorecard](docs/automation/demo/README.md#pilot-scorecard) identifies missing evidence. [Shared deployment](docs/runbooks/pilot.md) also requires identity, performance and recovery checks.

The [original network analysis](docs/implementation/1210_ACCEPTANCE.md#current-full-data-attempt) stopped at its graph limit. A [separate replay](docs/intelligence/NETWORK.md) processed the 10,335-node neighborhood. The broader campaign remains incomplete. No evidence links this network to the therapy case or establishes a fraud ring.

Fraud Buster is an independent proof of concept. No HHS or CMS endorsement is implied.

## Watch a case review

These recordings use historical HHS data and simulated analyst actions. You can watch them without installing Fraud Buster. The five-minute overview uses separate historical replays for the therapy and OIG examples.

| Demo | Length | What you'll see |
| --- | ---: | --- |
| **[Fraud Buster in five minutes](https://www.youtube.com/watch?v=R3cUwuzXJFM)** | 5:00 | Trace the G0463 increase to 142 source rows. Draft an unsent records request, simulate second review and verify the case export. [Replay guide](docs/demo/README.md) · [Transcript](docs/demo/Transcript.md) · [Captions](docs/demo/Fraud-Buster.vtt) |
| [OIG Deep Dive](docs/automation/demo/oig-deep-dive/OIG-Deep-Dive.mp4) | 3:21 | Follow 11 masked leads from source verification to human review. Check dental counts for O06, investigate account eligibility for O03 and inspect unsent requests. [Transcript, captions and replay](docs/automation/demo/oig-deep-dive/README.md) |
| [Exception-driven investigation](docs/automation/demo/Exception-Driven.mp4) | 3:21 | See how the [masked 97530 and 97110 replay](docs/automation/demo/README.md) prepares evidence and unsent requests, flags missing support and preserves human decisions. Separate simulations cover corrections, duplicate review and disagreement. |
| [Fraud Intelligence III](docs/playbook/demo/Fraud-Intelligence-III.mp4) | 6:11 | Discover 97110 from the 97530 lead. Investigate missing servicing IDs, compare other billers and prepare an unsent request for both codes. [Transcript and verification](docs/playbook/demo/Fraud-Intelligence-III.md) · [Captions](docs/playbook/demo/Fraud-Intelligence-III.vtt) |
| [97530 Deep Dive](docs/playbook/demo/97530-Deep-Dive.mp4) | 7:38 | See why the real Medicaid lead remains open. Compare a reporting correction with an independently checked billing error in separate simulations. [Transcript and verification](docs/playbook/demo/97530-Deep-Dive.md) · [Captions](docs/playbook/demo/97530-Deep-Dive.vtt) |
| [Fraud Playbook II](docs/playbook/demo/Case-Worklist-Demo_20261219.mp4) | 6:17 | Trace a billing surge that coincided with missing servicing IDs, inspect a lead the 6× rule would drop and follow the evidence through independent review. [Chapters and transcript](docs/playbook/demo/Case-Worklist-Demo_20261219.md) |
| [Fraud Playbook](docs/playbook/demo/Case-Worklist-Demo_20261218.mp4) | 5:13 | See [what the Playbook adds](#what-the-fraud-playbook-adds). Investigators can review overlapping alerts together, compare peers and check for missing provider IDs. |
| [Original case worklist](https://github.com/tauliang/fraud-buster/pull/94#case-worklist-demo) | 10 min | Open a case, trace the monthly counts, draft a records request and export the evidence and outstanding questions. |

[Explore the five flagged windows offline](docs/playbook/demo/Case-Worklist-Demo_20261218.html) · [Read the transcript and evidence](docs/playbook/demo/README.md) · [Original recording chapters](#original-case-worklist-chapters)

On GitHub, choose **Download raw file** on the MP4 or HTML page. Open the HTML in a browser and select **Explore data**. Raise the threshold from 4× to 6× to see why the May T1021 alert still qualifies while June falls below the threshold.

<details>
<summary>Worked T1021 example and chapter guides for the earlier recordings</summary>

### One lead an analyst can check

For one billing provider, the median monthly count of released claim lines for service code **T1021** was **13,921.5** over six months. Every month from March through May 2022 exceeded six times that baseline. The lowest of the three months had **85,687** released claim lines.

![For T1021, monthly counts ranged from 12,269 to 15,616 over the six baseline months, then reached 85,687, 99,371 and 95,899. Each exceeded the screening threshold of 55,686.](docs/evidence/t1021-growth.svg)

**The next question** is whether the provider changed how it reported units or delivered services. An analyst can check the original rows, record competing explanations, request the applicable billing rules and adjudicated records, and export the unresolved case for follow-up. The public counts alone cannot establish visits, hours of care, improper payments or fraud. [See the calculation and limits](docs/EXECUTIVE_BRIEF.md#how-to-read-the-example).

### What the Fraud Playbook adds

The May and June 2022 alerts for the T1021 biller above share eight of nine months. The Playbook groups them into one episode and keeps both calculations available. The timestamps below refer to the [Fraud Playbook recording](docs/playbook/demo/Case-Worklist-Demo_20261218.mp4).

| Time | Investigator's question | What the new view shows |
| --- | --- | --- |
| 01:33 | Did other billers see the same jump? | For the same code and dates, none of 87 billers with complete histories exceeded four times their own median in all three months. The view counts 98 incomplete histories separately. |
| 01:57 | Can I verify the calculation? | The first T1021 window covers 139 source cells. An analyst can locate the first row in the HHS file and draft a request for the billing rules in effect before and after the jump. |
| 02:29 | Does a 100% share mean one provider delivered all the care? | In the J0131 example, one cell holds all 227 lines for March 2023. None has a usable servicing provider ID, so the app shows provider concentration as unavailable. |
| 03:07 | Should a change in servicing providers raise a lead's priority? | Across 6,264 eligible episodes, complete turnover occurred 42 times during the baseline and 16 times when billing surged. That finding gives little reason to raise priority on turnover alone. |
| 04:13 | Can reviewers reach their own conclusions? | Both reviewers see the same counts. The app hides how the case was selected and keeps each opinion private until both reviewers submit. |

The [review study](docs/playbook/REVIEW.md) will compare independently supported concerns per investigator-hour.

### Original case worklist chapters

The [original recording in PR #94](https://github.com/tauliang/fraud-buster/pull/94#case-worklist-demo) requires repository access. The [24-case historical demonstration](docs/runbooks/REAL_DATA_DEMO.md#browser-walkthrough-and-recording) opens on **All authorized cases**. In the fictional demo, start on **Leads** or choose **Cases** to see **Assigned to me**.

| Time | What to look for |
| --- | --- |
| 00:50 | Trace the first billing change to the underlying monthly counts. |
| 04:05 | See exactly which records the analyst would need. A draft request sends nothing. |
| 06:10 | Review the T1021 example and the limits of a same-code comparison. |
| 07:25 | See why switching demo accounts cannot satisfy independent review. |
| 09:00 | Export a fixed copy of the evidence, decisions and outstanding questions. |

</details>

## Try the workflow

If you have saved cases, [record the existing project, volumes and evidence paths](docs/runbooks/upgrade.md) before rebuilding. Use distinct Compose project names and ports for the two local demos.

### Practice with fictional data

The fictional demo runs with Docker Compose v2 and needs no source downloads. The tested configuration uses 8 GiB of Docker memory. Run this command from the repository root.

```sh
docker compose up --build --wait --wait-timeout 300
```

Open [localhost:8080](http://localhost:8080), choose **Try fictional analyst** and inspect the R001 lead ending in September 2018. Follow the [local walkthrough](docs/runbooks/local-compose.md#follow-a-fictional-lead) to create a case, review it and export evidence.

Run `docker compose down` to stop the default fictional project. Named volumes retain your work. If 8080 is busy, [switch to port 8082](docs/runbooks/local-compose.md#port-and-resource-overrides).

### Replay G0463 with four HHS files

Start with a clean Git checkout, Docker Compose v2 and the four [pinned Parquet files](docs/evidence/hhs-source-manifest.json) in an external directory. Replace the example path with the directory’s absolute path. The launcher does not download HHS data.

```sh
export HHS_DATA_ROOT=/absolute/path/to/hhs/raw
COMPOSE_PROJECT_NAME=fraud-buster-real-demo FRAUD_BUSTER_PORT=8181 ./scripts/run-real-demo.sh
```

The [four-file demo](docs/runbooks/real-data-demo.md) mounts the files read-only, verifies all four and screens the Medicaid procedure file. Open [127.0.0.1:8181](http://127.0.0.1:8181), choose **Explore HHS data as analyst** and inspect G0463 through November 2024 in **Leads**.

The demo retains four flagged pairs and four unflagged controls. Only flagged pairs appear in the queue. Keep the local UI and exports private because they can show identifiers masked in the video.

Stop this project from the repository root. If you chose another project name, substitute it here too.

```sh
docker compose -p fraud-buster-real-demo -f compose.yaml stop
```

### Run a different investigation

- **Original 24-case worklist.** The [historical intake](docs/runbooks/SCREENING_INTAKE.md) needs the original publisher file, frozen screening inputs and a separate local database. Follow the [24-case launch guide](docs/runbooks/REAL_DATA_DEMO.md).
- **97530 and 97110.** The [therapy replay](docs/automation/demo/README.md#repeat-the-approved-run) reconstructs one case from the approved procedure file.
- **OIG exclusions.** The [OIG replay](docs/automation/oig.md#one-command-historical-acceptance) needs a separate exclusion snapshot in addition to the four HHS files.

## Verify the Fraud Playbook

[Fraud Playbook II](docs/playbook/README.md#fraud-playbook-ii) adds monthly servicing ID coverage, threshold comparisons and dated follow-up evidence. In the [historical threshold comparison](docs/playbook/COMPARISON.md#verified-release), a 6× threshold would drop 21,167 of 37,694 original episodes. The [blinded review study](docs/playbook/THRESHOLD_STUDY.md) checks whether those lost leads include independently supported concerns. Until investigators can measure that tradeoff, the live rule stays at 4× and the optional alert assistant stays off.

The [Fraud Playbook runbook](docs/playbook/README.md) walks through a synthetic example and an optional replay of the saved Medicaid screen. It explains why a change in servicing providers alone offers little reason to escalate a lead. The alternate ranking awaits independent review and the drafting trial is disabled by default.

## Build and verify

- [Python setup and tests](docs/implementation/LOCAL_DEVELOPMENT.md) · [React workspace and browser tests](web/README.md) · [Automated checks](https://github.com/tauliang/fraud-buster/actions/workflows/ci.yml)
- [Architecture](docs/architecture/ARCHITECTURE.md) · [Data pipelines](docs/architecture/DATA_PIPELINES.md) · [Detection and review](docs/architecture/DETECTION_AND_REVIEW.md) · [Review safeguards](docs/design/INDEPENDENT_REVIEW_AUTHORITY.md)
- [Implementation history](docs/plan/README.md) · [Real-data investigation](docs/runbooks/tryharder-investigation.md) · [Pilot evaluation](docs/runbooks/pilot.md)

### Keep source data outside Git

Set `HHS_DATA_ROOT` to the canonical absolute path of an existing directory outside the repository. The verification script rejects paths that traverse symbolic links. After installing the Python environment, verify all four [pinned publisher files](docs/evidence/hhs-source-manifest.json) with the following commands.

```sh
export HHS_DATA_ROOT=/absolute/path/to/hhs/raw
.venv/bin/python scripts/qualify_sources.py --memory-mb 8192 --spill-mb 20480 --output pilot-results/full-source.json
```

Use `--raw-root` for a single override. Git and Docker builds exclude `pilot-results/`. Keep raw data, private configuration, case exports and private recordings outside the checkout. Point shared deployments at the external data root through `scripts/deploy_pilot.py` for a read-only mount. See [deployment and restore](docs/runbooks/deployment.md) before moving a catalog or evidence store.

The CLI and distribution use `fraud-buster`, Python imports use `fraud_buster` and settings use `FRAUD_BUSTER_` alongside `HHS_DATA_ROOT`. The default fictional Compose project is `fraud-buster-local`. Each project name selects a separate set of named volumes.

## License

Fraud Buster is licensed under the [Apache License, Version 2.0](LICENSE). Third-party dependencies and source datasets retain their own terms.
