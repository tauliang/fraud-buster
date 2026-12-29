# Fraud Buster in five minutes

[Watch the video](Fraud-Buster.mp4) · [Read the transcript](Transcript.md) · [English captions](Fraud-Buster.vtt) · [Run the HHS demo locally](../runbooks/real-data-demo.md)

**What changed in September?** One Medicaid billing account reported 4,444 lines for G0463 in September 2024, 12.08 times the March–August median of 368. October reached 5,380. Even after a drop to 3,055 in November, the account stayed above the review threshold. An analyst needs to check whether a new location, consolidated billing or corrections explain the change.

The video follows that question from the lead queue to a verified case export. It uses masked application captures, explanatory charts and a synthetic female voice with a Chicago accent. The analyst and second reviewer are simulated. The records request stayed in draft. No referral or payment action occurred.

| Start | What to watch for |
| --- | --- |
| 0:00 | Compare September with the six-month median. |
| 0:20 | Verify four HHS files. Distinguish the source inventory from the selected sample. |
| 1:00 | Open G0463 and reproduce the rule from the monthly counts. |
| 2:00 | Move past the 100-row preview and query all 142 rows behind this alert. |
| 2:40 | Separate observations from explanations. Draft a request for records to tell them apart. |
| 3:20 | In a [separate therapy case](../playbook/demo/Fraud-Intelligence-III.md), follow 97530 to 97110. Both rose while servicing identification deteriorated. |
| 3:40 | In the [historical OIG replay](../automation/demo/oig-deep-dive/README.md), compare dental lead O06 with 697 peers. Test whether a data join duplicated a service. |
| 4:20 | Return to G0463. A second reviewer checks the rationale before the analyst exports version 7 with its source references and decision history. |

The two historical comparisons use excerpts from their linked demonstrations. They involve separate investigations. The four-file launcher recreates the G0463 investigation. It does not load the therapy or OIG replays.

## Reproduce the count check

From the [local demo](../runbooks/real-data-demo.md), choose **Explore HHS data as analyst**. In **Leads**, open G0463 through November 2024. The video substitutes “ID A” for the billing identifier. The local application and its exports can show source identifiers, so keep them private.

| 2024 | Mar | Apr | May | Jun | Jul | Aug | Sep | Oct | Nov |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Published lines | 269 | 333 | 403 | 311 | 482 | 915 | 4,444 | 5,380 | 3,055 |

The middle two baseline values are 333 and 403. Their average is 368. R001 requires each of the next three months to reach at least 100 lines and strictly exceed four times the median. All three exceeded 1,472 lines.

**View contributing rows** returns 142 aggregate rows for this account and code. The export maps all 227 rows in the demonstration cohort back to their publisher locations. [Check the inputs and results](../evidence/real-data-demo-validation.md#reproducing-the-g0463-review).

## What would resolve the lead?

Compare the billing roster and site opening dates before and after September. Reconcile a sample of original claims with visit records, servicing providers, adjustments and reversals. If a single service became multiple lines during publication, trace the transformation before drawing a conclusion. The 2024 counts are preliminary. Public aggregates alone cannot establish individual visits, payments, losses or fraud.

The five-minute MP4 includes 15 chapters and selectable English captions. If the repository viewer cannot play the file, download it and open it locally. The [SHA-256 checksum](Fraud-Buster.mp4.sha256) lets you verify the download.
