# Fraud Playbook II | What changed in December?

[Watch the narrated video](Case-Worklist-Demo_20261219.mp4) · 6:17 · 1080p · 17 chapters · English captions

Open the MP4 on GitHub and choose **Download raw file**. In your video player, select English subtitles to display the narration.

## What to watch for

| Start | Investigator question |
| --- | --- |
| 00:42 | Did the servicing IDs disappear at the same time that billing rose? |
| 01:43 | Which records could distinguish a file conversion from unsupported billing? |
| 02:25 | Which alerts would a sixfold threshold remove or split? |
| 03:47 | How can investigators check missed leads without revealing how they were selected? |
| 04:52 | What happens if a correction arrives after the 90-day checkpoint? |
| 05:14 | Does the alert rate still rise after accounting for changes in the eligible population? |

## Evidence and limits

The recording uses Fraud Buster screens and aggregate calculations from the February 9, 2026 [HHS Medicaid Provider Spending by HCPCS release](https://opendata.hhs.gov/datasets/medicaid-provider-spending/). It covers 2018–2023 and excludes preliminary 2024 windows. We masked provider identifiers and private record references. The narration uses a synthetic voice.

- **97530** shows what the [monthly history](../ATTRIBUTION_UI.md) adds. All 511 baseline lines had a usable servicing ID. The next 2,439 had none. Across all billers for this code, 22 of 52,046 eligible windows were flagged in 2022 and 56 of 59,018 in 2023. Those annual rates cannot explain any individual biller’s activity.
- **80053** shows how the [threshold replay](../COMPARISON.md) can split one episode. The minimum-to-median ratios for the windows ending in March, April and May 2019 were 6.12×, 5.70× and 6.03×.
- **90837** comes from the [blinded study](../THRESHOLD_STUDY.md). The episode fell out at 6×. The reviewers’ actions, opinions and time are simulated. Both [follow-up checkpoints](../FOLLOWUP.md) are pending. The day-91 correction is hypothetical.

No records request was sent. No private claims or patient files were used. The [fixed checklist](../ALERT_RESEARCH.md) is available offline. The optional AI assistant remained disabled. The demo establishes neither fraud nor an improvement in investigator outcomes.

## Transcript

### 00:00 · The December change

One Medicaid biller went from 147 claim lines in November to 569 in December. That same month, the IDs linking those lines to servicing providers disappeared. What would you check first? Let’s follow the evidence in Fraud Buster.

### 00:18 · Read the billing pattern

These are real counts from the public HHS Medicaid release. We’ve masked provider identifiers. In the provider dossier, open the growth episode for service code 97530. The first six months give us a median of 78.5 released lines. Each of the next three months clears four times that median, with at least 100 lines.

### 00:42 · Find the break in coverage

Now compare those counts with the new servicing ID history. Every one of the 511 baseline lines carried a usable servicing ID. Starting in December, none of the next 2,439 lines did. We have records for all three months. What’s missing is the link to the servicing provider.

### 01:03 · Distinguish a change from a recurring gap

How often does coverage disappear just as billing rises? We found 3,421 episodes whose first window ended in one published cell with no usable servicing ID. In nine out of ten, the gap lasted all nine months. Only this one went from full coverage to zero exactly when growth began.

### 01:24 · Trace the December submission

For a persistent gap, I’d start with the reporting specification. Here, I’d check the change in December. Choose Source on the December row. All 569 lines came from one published cell. That cell can combine many services. It can’t tell us how many people delivered them.

### 01:43 · Prepare a records request

Choose Prepare records request. Fraud Buster fills in the service code, dates and question. Did a file conversion drop servicing IDs? Compare the original payer submissions with the conversion logs. If the format stayed the same, ask for service records to check whether they support the billed volume. The investigator controls the draft. Nothing has been sent. Here's how I'd test for unsupported billing. Take a sample of the underlying claims from the payer. Match the service dates and billed units to the provider’s records. Check for reversals and corrected claims. If repeated charges still lack support, document the exceptions for a fraud investigator to examine.

### 02:25 · Test a stricter cutoff

Would a stricter rule help the team focus on the strongest leads? Under Runs, choose Compare thresholds. Select six times the baseline and run the comparison. Fraud Buster replays the same 2018 through 2023 records. The live rule stays at four. The review queue drops from almost 38,000 episodes to about 16,600.

### 02:48 · Count what disappears

Look at what the smaller total hides. First, 21,167 original episodes disappear completely. Another 16,474 stay together, although some get shorter. And 53 original episodes split in two. Those produce 106 entries in the smaller queue.

### 03:10 · Inspect a split episode

Open a split for code 80053. At four times baseline, March, April and May form one episode. At six, April falls just below the cutoff. March and May still clear it. Trace both pieces to the original before assigning work. Two entries can describe the same billing change.

### 03:30 · Return to the original service code

Filter the replay to 97530, the code we started with. Only 41 of 112 episodes still appear. Our December change survives. But losing 71 other leads raises a harder question. Would any have held up under investigation?

### 03:47 · Test the leads that drop out

To test that, we drew 20 entries from each queue. Each side gets the same limit of twenty investigator hours. Eight overlap. Each shared episode needs just one pair of reviews. Thirty extra examples bring the sample to 62. They cover lost, retained and split episodes. We keep those extra checks separate so they can’t inflate either queue’s results.

### 04:11 · See what a reviewer sees

Here’s a real episode lost at six times baseline. The reviewer won’t see how it was selected. The six earlier months have a median of 50.5. The next three all exceed 202. None clears the stricter threshold of 303. How would you check whether those services took place?

### 04:30 · Keep first opinions independent

Two demonstration accounts now illustrate the review. Their opinions are simulated. The first reviewer asks whether the payer changed the billing unit and records the time spent. The second gets the same evidence, without the first opinion or an AI suggestion. Only after both submit can they compare answers. Both leave this question unresolved.

### 04:52 · Track what arrives later

Open Evidence follow-up. There’s no independent record linked to this question. The app tracks what investigators knew at 90 and 180 days after the decision. Suppose a correction arrives on day 91. It can inform the later checkpoint while the earlier view stays intact. Until evidence arrives, a deadline alone can’t settle the case.

### 05:14 · Compare rates before explaining them

Back at the program level, alerts for 97530 rose from 22 windows in 2022 to 56 in 2023. More windows were eligible, too. Compare the rates per ten thousand eligible windows. The rate more than doubled, from 4.23 to 9.49. What could explain that rise?

### 05:37 · Ask what could disprove the idea

Start with the fixed checklist. Could a reporting change explain that increase? Ask the state data quality lead for dated ID completeness reports. Stable coverage would weaken that explanation. The optional AI assistant can suggest which check to run first. It stays off pending a controlled trial.

### 05:56 · Decide what warrants more work

The most useful lead here is a specific question. What changed in the December submission? Check the services against independent records before drawing any conclusion about possible fraud. Until investigators measure supported concerns per hour, a shorter queue alone is no reason to raise the cutoff.
