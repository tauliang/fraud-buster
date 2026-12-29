# Fraud Buster | The Fraud Playbook in practice

**[Watch Fraud Intelligence III](Fraud-Intelligence-III.mp4)** · 6:11 · [Chapters, transcript and verification](Fraud-Intelligence-III.md) · [WebVTT captions](Fraud-Intelligence-III.vtt)

Starting with 97530, Fraud Buster finds a simultaneous surge in 97110. See how the analyst checks the 30 other complete codes, identifies gaps in 77 histories and compares 2,291 billers. Two training cases show why restoring IDs and checking service volume require different evidence. The historical case remains open.

**[Watch 97530 Deep Dive](97530-Deep-Dive.mp4)** · 7:38 · [Chapters, transcript and test results](97530-Deep-Dive.md) · [WebVTT captions](97530-Deep-Dive.vtt)

The real HHS records show that usable servicing IDs disappeared as billing rose. Two separate simulations demonstrate how to test line splitting, examine payments and clinical evidence, resolve a disagreement and revisit a late correction. No financial finding was made about the historical biller.

**[Watch Fraud Playbook II](Case-Worklist-Demo_20261219.mp4)** · 6:17 · [Chapters, evidence and transcript](Case-Worklist-Demo_20261219.md)

In the follow-up demo, a biller’s monthly line count jumps from 147 to 569 as servicing ID coverage falls to zero. Follow the investigator from that change to a records request, a threshold comparison and a blinded review.

## Fraud Playbook I

**5 minutes 13 seconds · 16 chapters · Public HHS Medicaid data**

[![Fraud Buster groups 73,466 flagged windows into 37,694 episodes](Case-Worklist-Demo_20261218.png)](Case-Worklist-Demo_20261218.mp4)

[Captioned MP4](Case-Worklist-Demo_20261218.mp4) · [Interactive HTML](Case-Worklist-Demo_20261218.html) · [Narration](#narration)

On GitHub, select a file and use **Download raw file**. Open the MP4 in a video player or the HTML in a browser. Each file works on its own. The HTML includes narration, captions and an interactive threshold test.

## What changed for a reviewer

One biller’s T1021 alerts ending in May and June 2022 share eight months. The new timeline keeps both calculations under one episode. Across the 2018–2023 replay, 73,466 flagged windows became 37,694 episodes. That leaves 35,772 fewer timeline entries, a 48.7% reduction. The underlying flags are still available. The analysis does not measure hours saved, recoveries or detection gains.

| Start | What to look for | What a reviewer can do |
|---|---|---|
| 00:16 | A six-month median of 13,921.5 precedes three months with at least 85,687 released lines each. | Open the episode and verify that both windows meet the rule. |
| 01:33 | None of 87 other billers with full histories cleared the fourfold ratio in all three months. Another 98 had incomplete records. | Ask about geography, patient mix, payer rules and reporting batches. |
| 01:57 | The first T1021 window covers 139 source cells. | Inspect the source and draft a request for dated billing-unit definitions. No request was sent. |
| 02:29 | One J0131 cell contains every one of March’s 227 lines. No line has a usable servicing ID. | Leave provider concentration unknown and seek the underlying reporting records. |
| 03:07 | Complete servicing turnover appeared more often in the baseline than at growth onset. Switching the model’s concentration measure also changed many percentiles. | Keep the experimental signals out of live prioritization while investigators evaluate their usefulness. |
| 04:13 | Two demonstration accounts independently assess an unflagged control from the real sample. | Compare opinions after submission. Keep unresolved questions open for corroboration. |

## Try the examples

Open the HTML file in a browser and select **Explore data**. Switch between T1021 and J0131. Each alert retains six baseline months and three months under test. At the original 4× setting, all five windows pass. Set the multiple to 6×. T1021 still qualifies in May, while June falls short as the median changes. Select **Restore 4×** to return to the original calculation. This exercise changes only the selected window in the browser.

## Evidence and limits

- The [HHS Medicaid Provider Spending by HCPCS release](https://opendata.hhs.gov/datasets/medicaid-provider-spending/) is dated February 9, 2026. All analysis is retrospective. The primary timeline covers 2018–2023. The 7,378 preliminary 2024 windows stay separate.
- The screen requires every later month to exceed four times the baseline median and have at least 100 released claim lines. Missing months prevent evaluation. The peer comparison uses only the ratio test and excludes the subject.
- Of 73,466 flagged end months, 6,828 had one published cell and no usable servicing ID. A count of released lines cannot establish visits, improper payment, intent or fraud.
- The provider-turnover check covered 6,264 eligible first windows. It found 42 complete changes between baseline blocks and 16 at growth onset, with one episode in both groups. Preliminary 2024 data yielded no independent matched pairs under the protocol.
- The T1021 model comparison held training observations and model settings fixed. Of 2,438 later observations, 2,330 changed percentile. The mean absolute movement across all observations was 2.74 percentile points. This test measured sensitivity.
- A separate retrospective review sample contains 60 observations from 2022–2023. It uses existing scores and includes 20 baseline selections, 20 model selections, 10 borderline observations and 10 unflagged controls. No pair of investigators has completed the study. The proposed measure counts independently supported concerns per reviewer-hour, including unresolved work.
- Recorded app views come from an isolated local system. Provider IDs are masked. Dates, codes and unusual counts may still permit matching to the public file. The analyst’s draft and both reviewer decisions were simulated. The voice is synthetic. Assisted drafting in Fraud Buster remained off.
- The replay checked 768 partitions and matched the [saved aggregate results](https://github.com/tauliang/fraud-buster/blob/19d812f0727f46f6d727455722808fae58219c89/docs/playbook/replay.json) byte for byte. See the [reproduction guide and decision criteria](https://github.com/tauliang/fraud-buster/tree/19d812f0727f46f6d727455722808fae58219c89/docs/playbook).

## Narration

### 00:00 · Follow one billing change

One Medicaid billing pattern triggered two alerts. Should an investigator open two reviews? Let’s follow the actual counts through Fraud Buster’s new Playbook. The data comes from the public HHS Medicaid release. We’ve masked provider identifiers.

### 00:16 · Spot the jump

Start with the original calculation for billing code T1021. This table counts released claim lines. Across six months, the median was just under 14,000 lines. In March 2022, the count jumped above 85,000. April and May were higher still. All three months cleared the rule’s fourfold threshold and its minimum of 100 lines.

### 00:40 · Check the overlap

Move forward a month. June also qualified, even with a new baseline. Look at the two time periods together. They share eight of their nine months. Counting these as separate events could send two analysts back to the same records.

### 00:54 · Open the growth episode

In the updated provider dossier, expand Growth episode. Both alerts sit under one heading. Here’s the calculation ending in May, with all nine counts and three ratios. Scroll down to June. The second calculation is still available, so a reviewer can check either one.

### 01:12 · Measure the difference

Now apply that grouping across the national data through 2023. Over 73,000 flagged windows become just under 38,000 episodes. That’s 48.7 percent fewer timeline entries. Every underlying flag remains available. We haven’t measured how much investigator time that saves.

### 01:33 · Compare similar billers

Back in the original dossier, we had the counts but no peer comparison. The updated view checks other billers for the same code over the same nine months. Of 87 with complete histories, none crossed four times their own median in all three months. Another 98 had missing months. Geography, patient mix and reporting practices could still explain the difference.

### 01:57 · Trace the numbers

Before asking for records, select Inspect source for May. Fraud Buster traces the nine months to 139 cells in the publisher’s file. The first row location and a fingerprint let a second analyst check the evidence.

### 02:12 · Ask a testable question

One possible explanation is a change in billing units. Did the reporting unit change in March? Here I enter a request for dated guidance and the unit definitions before and after the jump. I save it as a draft. Nothing has been sent, and the question stays open.

### 02:29 · Read a 100% share carefully

A second example shows why the distinction matters. Look at March 2023 for code J0131. All 227 released lines appear in one cell. That’s the 100 percent on screen. But none of the lines has a usable servicing provider identifier. How many providers delivered the care? We can’t tell. The next step is to check the reporting records.

### 02:54 · Count the missing identities

The same pattern appeared in 6,828 flagged end months, about one in eleven. Showing coverage separately keeps one reporting cell from looking like proof of a single provider.

### 03:07 · Test a competing explanation

Could a complete change in servicing providers help prioritize these episodes? In 6,264 eligible episodes, we checked for a complete change between consecutive three-month groups. It happened 42 times during the baseline, and only 16 times as billing surged. That comparison gives us little reason to move a case up the list.

### 03:31 · Challenge the ranking

We also tested what happens when the model uses identified providers to measure concentration. For T1021, more than 2,300 percentiles moved. The average shift across all observations was about 2.7 points. A different order doesn’t tell us which leads hold up. This test left the live queue alone.

### 03:52 · Set up a fair comparison

To measure real value, we froze a separate sample of 60 observations. It includes 20 from the baseline list, 20 from the existing model, ten borderline examples, and ten unflagged controls. The aim is to compare independently supported concerns per hour, including time spent on unresolved reviews.

### 04:13 · Keep the first review private

Let’s walk through one real control. The two reviewers and their decisions are simulated. Each sees the same nine counts. The app hides how the example was selected. The first reviewer wants to check the reporting period and records the outcome as unresolved.

### 04:29 · Compare only after both submit

Now switch accounts. The second reviewer starts with an empty rationale field, and the first opinion stays hidden. After both submit, the app reveals both explanations for comparison. Both chose unresolved. Agreement here means they still need evidence from the payer.

### 04:46 · Decide what to use

So what changes for an investigator? Open one episode, compare it with peers, and trace the counts to their source. When identities are missing, ask for records before drawing conclusions. Keep the experimental ranking on hold and assisted drafting off until independent reviews show a benefit. These public counts point to questions worth asking. They can’t establish fraud or financial loss.
