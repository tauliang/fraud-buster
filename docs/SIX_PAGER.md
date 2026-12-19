# Evaluating Fraud Scout for Medicaid review

**For HHS and CMS program integrity leaders** · December 19, 2026

## Introduction

**Authorize up to 40 staff hours over 30 calendar days to determine whether we can fairly test two ways of prioritizing Medicaid billing leads.** A program integrity sponsor, a data steward and an evaluation lead would share that budget. Keep Fraud Scout’s current screening rule in place. Funding the test would require a separate decision.

Consider one Medicaid biller. Its monthly count for service code 97530 rose from 147 claim lines in November to 569 in December, well above its six-month median of 78.5. In December, the public file also stopped showing usable identifiers for servicing providers. Did service volume change? Did the payer change how it reported that activity?

Fraud Scout brings the monthly counts, provider identifiers and original source locations together. An analyst can trace the break to December, draft a request for the file conversion history and show the next reviewer what remains open. A reporting error could explain the missing identifiers while leaving the increase in volume unexplained.

The project flags sustained increases above four times the baseline median (4×). It groups consecutive alerts into episodes. Raising the threshold to 6× would shrink the historical queue by 56%. The December example survives both rules, but 71 of 112 episodes for the same code disappear. How many of those leads would have justified further work?

A [trial run](playbook/THRESHOLD_STUDY.md) exposed the biggest obstacle. None of the 62 sampled episodes had independent evidence that met the study’s criteria for a historical provider exclusion. No investigators reviewed the sample. We cannot tell which rule would yield more independently supported concerns per hour of work.

We recommend first finding out whether a payer can supply independent findings about the services billed. If that evidence is unavailable, leadership can stop before committing investigators to a test that cannot answer the question. This assessment authorizes no provider contact, referral or payment action.

<!-- page -->

## Goals

The assessment would start on sponsor approval. Reserve 12 hours to check access, 20 to reproduce the evidence and eight to prepare the recommendation. The sponsor should stop at the first missed milestone or when the team has spent 40 hours.

**By day 10, identify an eligible source.** The data steward should document the coverage, dates and permitted use of at least one independent historical source for the question the sponsor chooses. A source can cover a provider without showing any reason for concern.

**By day 20, reproduce all 62 evidence packets.** The trial run verified one packet against its source. The evaluation lead should rebuild all 62 from the original inputs and reconcile every monthly count. Report each failure and leave the original sample intact.

**By day 30, recommend whether to fund the study.** Give leadership a signed assessment with measured preparation time, staffing costs and a plan to compare independently supported concerns per investigator-hour. Neither queue has a measured rate today. If the assessment stops early, document the gaps and the work needed to address them.

## Tenets

**Test an alternative explanation for every lead.** Record a plausible reason for the change and the evidence that could settle it. If a reporting format changed, check the effective date before inferring that service volume changed.

**Preserve the investigator’s first judgment.** Two people should see the same evidence without seeing the selection rule or each other’s opinion. Keep both judgments when a third person resolves a disagreement. Leave AI assistance off during the first review.

**Account for the leads a stricter rule would miss.** Preserve a path back to every original calculation. Inspect what disappears when a rule changes. Keep missing records and inconclusive reviews visible so a method cannot look better by dropping difficult work.

**Keep decisions with authorized people.** A billing anomaly can justify a question. It cannot establish fraud. Any action affecting a provider requires independent evidence and the responsible program’s own review.

<!-- page -->

## State of the business

Fraud Scout is an independent project for reviewing unusual billing patterns. Its historical test uses the February 9, 2026 [HHS Medicaid Provider Spending file](https://opendata.hhs.gov/datasets/medicaid-provider-spending/). The file contains about 238 million aggregate rows. Fraud Scout evaluated 53,812,792 complete nine-month windows from 2018 through 2023 and kept 7,378 preliminary 2024 flags separate.

### How a billing change reaches an investigator

For one billing identifier and service code, the screen takes the median monthly claim-line count over six complete months. The median must be positive. In each of the next three months the count must reach at least 100 lines and exceed four times that median. A missing month breaks the sequence.

A single surge can trigger the rule repeatedly as the window moves forward. Fraud Scout groups consecutive flagged months for the same biller and code into an episode. At 4×, this turns 73,466 flags into 37,694 timeline entries while preserving each calculation. The resulting 48.7% reduction in entries tells us how much overlap the system removes. Time savings remain unmeasured.

### What changes when the cutoff rises

The [historical replay](playbook/THRESHOLDS.md) applies each cutoff to the same eligible windows. A biller can appear in several episodes, including episodes for different services.

| Cutoff | Flagged windows | Episodes | Distinct billing IDs |
| --- | ---: | ---: | ---: |
| 4× | 73,466 | 37,694 | 16,324 |
| 5× | 46,119 | 24,167 | 11,382 |
| 6× | 31,143 | 16,580 | 8,413 |
| 8× | 16,883 | 9,084 | 5,253 |

### What investigators can verify today

The team checked all 24 demonstration cases against the original data. Analysts can inspect the source rows, compare other billers, draft a records request and export a dated account of the review. The examples were selected for unusually high growth or volume. That selection and the simulated reviewer actions limit what we can learn about typical results. We cannot estimate fraud prevalence, improper payments or savings from these cases.

<!-- page -->

## Lessons learned

### The timing of the gap points to the December submission

In the [97530 example](playbook/demo/Case-Worklist-Demo_20261219.md), all 511 claim lines in the six baseline months carried a usable servicing provider identifier. The median was 78.5 lines per month. Each of the following three months exceeded 314 lines. None of those 2,439 lines carried a usable identifier. The first month of the surge coincided exactly with the loss of coverage.

The [nine-month history](playbook/EXHIBITS.md) changed how we interpret that gap. In 3,421 episodes, the last month of the first flagged window showed a single published row with no usable servicing identifier. Of those episodes, 3,082 lacked usable identifiers throughout. Another 338 had mixed coverage. Only the 97530 example went from complete coverage to zero at the start of growth. That timing points to a specific submission to check. Rarity alone tells us little about intent.

### A stricter cutoff can split one lead into two

At 6×, the queue shrinks by 21,114 entries. Tracing each [original episode](playbook/COMPARISON.md) shows that 21,167 disappear, 16,474 survive as a single episode and 53 each split in two. For code 80053, the ratios for March, April and May were 6.12, 5.70 and 6.03 times baseline. Removing April leaves two entries. If the team assigns them separately, two investigators could spend time on the same billing change.

### A provider exclusion cannot tell us whether a service occurred

The trial run exposed a mismatch between the question and the evidence. The current study accepts a narrowly defined historical provider exclusion as corroboration. A match would prompt an investigator to check whether the provider was eligible to bill Medicaid that month. Checking the service itself calls for different records.

Two reviewers who read the same aggregate could agree and still be wrong. If the sponsor wants to measure unsupported billing, the study needs independent findings about the services. To learn whether Fraud Scout itself saves time, the team would also need to compare it with the usual review process on comparable cases. Testing two thresholds alone cannot answer that question.

<!-- page -->

## Strategic priorities

### Choose the question before examining any new results

The first ten days should establish what an authorized reviewer can independently verify. Start with evidence about whether records support billed services. Check that a payer can document both supported and unsupported charges. A file limited to adverse findings would hide how many other claims the payer checked.

Ask a payer partner whether dated findings from completed claim reviews are available under an approved arrangement. In the December example, a reviewer would first compare the incoming submission with the conversion log. If the increase persists after correcting for format changes, the reviewer could reconcile billed units with dated service records and check for reversals or replacement claims. Record both explanations and exceptions.

This approach needs its own outcome definition, approval and scoring tests before a fresh draw. A payer finding cannot be added retroactively to the frozen exclusion study. Keep protected records in the authorized source system. The assessment should establish access conditions without importing patient records into the demonstration.

If the sponsor chooses to study exclusion risk, the [current protocol](playbook/REVIEW.md) requires an authoritative Medicaid exclusion without a waiver. It must match the exact billing provider identifier, apply to that role, cover the full service month and have been known by the study cutoff. A current list cannot reconstruct that history. Check coverage across the eligible population. Selecting only providers with known exclusions would bias the comparison.

### Rehearse the work before asking investigators to commit

Use days 11 through 20 to reproduce the sample and measure preparation effort. The original draw excluded 170 episodes tied to demonstration providers or related entities. The team selected 20 entries from each queue. Eight appeared in both, leaving 32 distinct originals. The team added ten examples each from the lost, retained and split groups to see how the rule affected each group. These 30 bring the total to 62.

Keep these packets for rehearsal. The walkthrough already reveals one episode that 6× would drop. A fresh study should exclude exposed examples and related entities before selection, document those exclusions and keep the new sample private.

<!-- page -->

### Give each queue the same review budget

By day 30, the evaluation lead should estimate the cost of two independent investigators and a separate verifier. The current design gives each queue 20 selections and 20 active investigator-hours. That allows an average of one hour per selection across both reviewers, including any adjudication and verification.

Review a shared packet once. Charge its time to both queues and count the actual staff cost once. Budget separately for checks outside both queues. Include time spent on unresolved, repeated and excluded work. Stop when the team completes the sample or reaches the time limit. Never replace a difficult case to finish the sample.

Count each related provider group once per queue when both original reviewers support the concern and a third investigator signs an assessment verifying the independent evidence. Divide that count by the total investigator-hours charged to the queue.

Each queue needs 20 distinct groups from 20 selections. One duplicate could prevent a comparison. Both queues also need at least one supported concern. Incomplete work, unresolved reviews, missing corroboration or a time overrun would leave the comparison unmeasured. Even if 6× yields more concerns per hour in this sample, examine the supported leads it lost before considering a larger test.

### Keep later evidence and deployment decisions separate

At [90 and 180 days](playbook/FOLLOWUP.md) after the first opinions become visible, report only evidence available and linked in Fraud Scout by each date. A correction received on day 91 can inform the later account. It cannot change the day 90 record or the original score.

Before any shared pilot, require [operational qualification](runbooks/pilot.md), including verified access, an isolated restore and a full build within four hours. During the build, at least 95% of lookups should finish within two seconds with five concurrent users. A separate investigator evaluation must include unflagged controls and cases near the cutoff.

**Decision requested.** Authorize the assessment and retain 4×. Stop if the team cannot establish access, reproduce the packets or finish within 40 hours. Otherwise, return the study proposal to leadership for a funding decision. Fraud Scout is independent of HHS and CMS. Neither agency’s endorsement is implied.
