# Fraud Intelligence III | Two codes, one open investigation

**[Watch the 6:11 walkthrough](Fraud-Intelligence-III.mp4)** · [English captions](Fraud-Intelligence-III.vtt) · [Masked replay receipt](../../intelligence/REPLAY.json) · [Previous walkthrough](97530-Deep-Dive.md)

**The lead warrants a two-code records request.** Fraud Buster linked 97530 and 97110 on one billing account. From December 2022 through February 2023, 5,315 of 5,363 published lines across the two codes lacked a servicing identifier. Why the identifiers were missing remains unresolved. The public data cannot establish who delivered care, whether the units were supported or whether any payment was improper. The request remained an unsent draft.

This chaptered video uses masked captures from the running application and local synthetic narration. The underlying historical counts come from the [HHS Medicaid provider spending release](https://opendata.hhs.gov/datasets/medicaid-provider-spending/) published on February 9, 2026. Analyst actions and the next review date are illustrative. Orange chapters use separate synthetic evidence. The blue chapter summarizes an independent engineering benchmark. There is no evidence linking that graph to the historical biller.

## Reproduce the result

Use the [locked development environment](../../implementation/LOCAL_DEVELOPMENT.md). The protected archive, raw release and registered dossier must stay outside version control. Follow the [source selection](../../deep-dive/SOURCE.md) and [case setup](../../intelligence/WORKSPACE.md). In the operator shell, point `CAMPAIGN_ROOT` and `HHS_DATA_ROOT` at the archived campaign and original read-only raw directory.

```sh
umask 077
check=$(mktemp -d)
PYTHONPATH=src TMPDIR="$check" .venv/bin/python -m fraud_buster.deep_dive.replay_receipt \
  --root "$CAMPAIGN_ROOT" --raw-root "$HHS_DATA_ROOT" > "$check/receipt.json" &&
  cmp "$check/receipt.json" docs/intelligence/REPLAY.json
```

The recorded comparison used the original selection, six complete baseline months, three scoring months and six follow-up months. The [monthly checks](../../intelligence/HISTORY.md) and [comparison denominators](../../intelligence/COMPARISON.md) include the eligibility rules, exclusions and independent cross-check. The deterministic replay receipt has SHA-256 `8235fc93b6e0fa3d4208f6f930bb3d808c3ce1e02df394a53172badc334ee5e7`. Stop if the replay fails or differs. Use the [separate network replay](../../intelligence/NETWORK.md) for the performance chapter.

### Record and reset

1. Follow the [disposable server instructions](../../deep-dive/RECORDING.md). Use a dedicated local machine, a private operator bundle and independent canonical source and artifact mounts. Open the application on loopback. Sign in off camera. Keep URLs, credentials, record keys, downloads and raw coordinates out of the recording.
2. From **Cases**, open the historical lead, expand **Related codes**, inspect December and August, compare both groups and link the result. The recording server publishes the approved comparison during intake. It blocks restricted downloads. The historical case starts with no payer or registry evidence.
3. Use distinct disposable databases, ports and browser contexts for both training cases. Start the split scenario with `DEEP_SCENARIO=split` and the other with `DEEP_SCENARIO=exception`. Leave the historical bundle variable unset in both. Link the comparison, expand **Billing volume request**, choose **Received**, enter the exercise access basis and select **Audit · v1**. The first scenario also contains a simulated reactivation. The standalone network exercise uses the [cluster browser fixture](../../../web/e2e/network.spec.ts). All displayed provider keys and row digests in that fixture were masked.
4. Return to the historical case and check that both questions remain open. Set a review date on both draft requests. Save **Seek records** for **Both questions** and create a draft export. The recording reached version 5 with one leadership draft, two open questions, no payer ledger and no verified difference. The historical summary download succeeded. The restricted record was denied. No request, payment change or referral occurred.
5. Stop Vite and use the local shutdown route in the recording instructions for each isolated server. Wait for pytest to clean up. Start fresh servers to repeat. Never reset the original campaign or source mounts.

## Acceptance and local verification

Scoped coverage includes Python statements and branches. The table reports the local story runs in issue order. Test groups overlap. The full Python run passed 1,560 core and 321 analytics tests at **94.62%** combined coverage. All five opt-in Docker Compose lifecycle tests skipped by the default suite passed separately. The web build passed with a chunk-size warning. All 223 web tests passed with 99.49% line and 95.24% branch coverage. All 17 end-to-end journeys passed in Chromium.

| Criterion | Video | Test or measurement | Scoped result |
| --- | --- | --- | --- |
| AC01 · #126 · Reproduce both histories | 00:16, 01:15 | [Monthly provenance](../../../tests/unit/deep_dive/test_code_history.py) and the [masked receipt](../../intelligence/REPLAY.json) | 13 passed · 93.53% |
| AC02 · #127 · Discover the companion and recovery | 00:38, 01:53 | [Growth and attribution](../../../tests/unit/deep_dive/test_related_codes.py) | 26 passed · 98.69% |
| AC03 · #128 · Explain both denominators | 02:12, 02:33 | [Peer checks](../../../tests/unit/deep_dive/test_code_comparison.py) | 34 passed · 96.67% |
| AC04 · #129 · Distinguish dated records and gaps | 02:52, 04:18 | [Provider history](../../../tests/unit/deep_dive/test_provider_context.py) and [source contract](../../intelligence/PROVIDER.md) | 20 passed · 100% |
| AC05 · #130 · Replay the oversized scope | 03:25 | [Checkpoint tests](../../../tests/integration/investigations/test_graph_progress.py) and [three measured runs](../../intelligence/NETWORK.md) | 55 passed · 92.89% |
| AC06 · #131 · Challenge a network | 03:45, 04:02 | [Hub and membership tests](../../../tests/unit/investigations/test_network_context.py) and [connection view](../../intelligence/CONNECTIONS.md) | 8 passed · 100% · 10 UI tests |
| AC07 · #132 · Link the timeline | 00:38, 01:34 | [Case authorization and revisions](../../../tests/integration/deep_dive/test_comparison.py) | 33 passed · 93.92% · 7 UI tests |
| AC08 · #133 · Separate reporting from volume | 04:33, 04:52 | [Correction and duplicate checks](../../../tests/unit/deep_dive/test_paired_review.py) and [two simulations](../../intelligence/PAIRED_REVIEW.md) | 82 passed · 100% |
| AC09 · #134 · Prepare a draft and protect the review | 05:10, 05:22, 05:37, 05:51 | [Restricted export checks](../../../tests/integration/deep_dive/test_comparison.py) and [field guide](../../intelligence/BRIEF.md) | 36 passed · 96.83% · 14 UI tests |
| AC10 · #135 · Verify playback and repeat the journey | 00:00–06:11 | [Recording checks](../../../tests/unit/deep_dive/test_replay_receipt.py), [simulation checks](../../../tests/integration/deep_dive/test_demo_fixture.py) and [browser journey](../../../web/e2e/deep.spec.ts) | 23 passed · 95.07% |

Use the [repository workflow](../../../.github/workflows/ci.yml) to repeat the split coverage run, browser suite and Compose acceptance. CI fixtures contain no HHS records. The protected replay and benchmark run separately. To check playback from a clean checkout, open the MP4 in a player that supports H.264, AAC, embedded English subtitles and chapter navigation. A separate WebVTT file is included. The following command decodes the full picture and audio.

```sh
ffmpeg -v error -xerror -i docs/playbook/demo/Fraud-Intelligence-III.mp4 -map 0:v -map 0:a -f null -
```

## Narrated walkthrough

### 00:00 · One billing lead. Two questions.

*Historical review  /  HHS Medicaid*

In the Fraud Buster worklist, one historical Medicaid case is open. Start with 97530. Did the number of services really change? And why did the identifiers for the people delivering them disappear? The analyst account is fictional. The published counts are real.

### 00:16 · Service months and publication dates tell different stories

*Historical review  /  HHS Medicaid*

The service pattern changed in December 2022. The three-month test first finished in February 2023. HHS published this file on February ninth, 2026. We are looking back. During the baseline, all 511 published lines had a usable servicing ID. During the increase, none of the 2,439 lines did.

### 00:38 · Discovering 97110 under the same billing ID

*Historical review  /  HHS Medicaid*

Open Related codes. I never entered a second code. Fraud Buster scanned the biller’s other procedures and found 97110. Look at the six-month medians. They were 78.5 and 145.5 lines, respectively. Each has its own threshold.

### 00:55 · The growth rule holds for three consecutive months

*Historical review  /  HHS Medicaid*

Read across December. The first code rises to 569 lines, the second to 748. In each of the next two months, both stay above four times their own median and reach at least 100 lines. Coverage falls to zero immediately on the first code. On the second, a few identifiers survive December.

### 01:15 · Check the December total against published rows

*Historical review  /  HHS Medicaid*

Select December to see the source breakdown. On the second code, two aggregate rows account for 48 lines with usable identifiers and 700 missing them. That adds up to 748. The protected row map lets an authorized investigator retrace the calculation. Published lines alone cannot tell us how many visits occurred.

### 01:34 · 5,315 missing servicing IDs across 5,363 lines

*Historical review  /  HHS Medicaid*

I link the comparison to the original case. It keeps one assignment and records the evidence version. Across both codes in those three months, 5,315 of 5,363 lines lack servicing identifiers. The first question for the custodian is where those values disappeared.

### 01:53 · The gap persists through July. August brings a partial return.

*Historical review  /  HHS Medicaid*

Look past the original test. From March through July, neither code has a usable servicing ID on any published line. In August, 62 of 621 and 72 of 772 have one. That is roughly one in ten. These later months help investigate the change. They played no part in triggering the screen.

### 02:12 · Thirty other complete histories retained full coverage

*Historical review  /  HHS Medicaid*

Now compare this biller’s other codes. All 30 with complete histories retained identifiers on every one of 26,552 lines during the increase. But 77 codes have incomplete histories. Their available records include 2,694 lines missing identifiers. The reporting problem could extend beyond this pair.

### 02:33 · One qualifying biller among 2,291 eligible billers

*Historical review  /  HHS Medicaid*

The second comparison asks a different question. Of 2,291 billing identifiers with positive counts on both codes in all nine months, just one met both growth tests. That includes this biller. We chose the pair after seeing the lead. The result helps prioritize review. It cannot estimate the probability of fraud.

### 02:52 · Which provider records are missing?

*Historical review  /  HHS Medicaid*

Here the provider history is unavailable. Ask for enrollment and reactivation records, verified organization changes, and the dates when each record became available. A shared location cannot establish ownership. Missing servicing identifiers cannot identify who provided a service.

### 03:09 · Keep billing volume and reporting quality separate

*Historical review  /  HHS Medicaid*

No approved payer audit has arrived. All four questions remain unresolved. A conversion error could explain missing fields. A staffing change or a change in billing units might explain growth. To tell those apart, we need evidence from different stages of the reporting process.

### 03:25 · A separate network now completes after a restart

*Engineering benchmark  /  Separate scope*

This is a separate engineering benchmark. No evidence connects this network to the historical biller. The original run stopped above ten thousand nodes. The new worker retained all 10,335 nodes and 10,590 observations. A restart reused all three completed months and reproduced the same output. This measures processing capacity.

### 03:45 · Check the limits before interpreting a group

*Simulation  /  Network checks*

In this simulated network, all 140 lines in scope have usable identifiers. Even so, the previous month cannot support a unique comparison. There are too few members to test what happens when we remove the busiest provider. Neither check establishes a stable group.

### 04:02 · An observed billing relationship needs independent support

*Simulation  /  Network checks*

Here the billing and servicing roles are visible on 120 lines. The source agrees with the count. The relationship weight reflects the volume of activity between these providers. There is no verified affiliation record. An observed connection alone cannot establish common control.

### 04:18 · What if enrollment changed in December?

*Simulation  /  Reporting change*

Now we are in a separate training case. A simulated registry record shows a reactivation effective December first. Its effective date and the date it entered the review differ. That timing gives us a plausible explanation to check against staffing and payer records.

### 04:33 · Restoring IDs leaves the volume question open

*Simulation  /  Reporting change*

In this first simulation, the ID loss begins at conversion. Correcting the mapping restores 2,439 identifiers on the first code and 2,876 on the second. The line count changes by zero. We have explained a data defect. We still need evidence of the underlying services.

### 04:52 · A correction leaves one possible duplicate

*Simulation  /  Corrected claims*

In a different simulation, the payer replaces a line under another code. Fraud Buster follows that correction to its final decision. One possible duplicate remains on 97110. Check the encounter, modifiers and documented units before reaching a conclusion. Two codes on the same day can be legitimate.

### 05:10 · Back in the historical case, both questions remain open

*Historical review  /  HHS Medicaid*

Return to the historical review. Neither simulated audit appears here. Both identifier findings and both volume findings are still unresolved. There is no verified amount and no basis here for payment action.

### 05:22 · Recommend obtaining records for both questions

*Historical review  /  HHS Medicaid*

I choose Seek records for both questions. The recommendation calls for two separate checks. Trace the reporting changes in December and August. Then reconcile corrected units against payer decisions. Saving the draft leaves the review with the assigned analyst.

### 05:37 · The leadership summary contains no provider identifiers

*Historical review  /  HHS Medicaid*

The leadership draft keeps the published counts, the two open questions and the limits of the evidence. No payer lines have been verified, so the difference is unavailable. The separate restricted record stays within the authorized review environment.

### 05:51 · Next, identify the custodian and verify both changes

*Historical review  /  HHS Medicaid*

Here is the unsent request for both codes. The reviewer has a follow-up date. The state, payer and custodian are still unknown. Confirm them and the authority to request records. Then obtain field mappings, conversion logs and corrected adjudications, including units and applicable rules. Nothing has been sent. The case remains open.
