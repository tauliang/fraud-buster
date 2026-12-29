# Fraud Buster findings on Medicaid billing

**For HHS and CMS program integrity leaders** · December 19, 2026

## Introduction

**Fraud Buster flagged 37,694 episodes of sustained billing growth across 16,324 distinct billing identifiers in the 2018–2023 Medicaid data.** One lead warrants a closer look. For service code 97530, one biller’s published count rose from 147 claim lines in November 2022 to 569 in December. That same month, usable servicing provider identifiers disappeared from the published records for that biller and code.

### The 97530 lead in therapeutic services

The [monthly record at 00:50](playbook/demo/Case-Worklist-Demo_20261219.mp4) shows a six-month median of 78.5 lines before December. Each of the next three months exceeded seven times that median.

| Service period | Published lines | With usable servicing ID | Coverage |
| --- | ---: | ---: | ---: |
| June–November 2022 | 511 | 511 | 100% |
| December 2022 | 569 | 0 | 0% |
| January 2023 | 1,065 | 0 | 0% |
| February 2023 | 805 | 0 | 0% |

**All 511 baseline lines carried a usable servicing ID. None of the next 2,439 did.** Among 3,421 episodes whose first flagged window ended with one published row and no usable servicing ID, this was the only one that went from full coverage to zero exactly when growth began.

The team also checked [24 selected demonstration cases](implementation/EPIC93.md) against the original HHS data. Those checks verified the calculations. **No fraud or financial loss has been confirmed.** For 97530, investigators first need to determine whether a reporting change explains both the missing identifiers and the jump in lines. Any unexplained volume calls for a review of services and payments.

**Decision requested.** Authorize up to 40 staff hours over 30 days to trace the 97530 lead to its source and establish which records an authorized team can examine. Keep the current screening rule in place while that work proceeds.

<!-- page -->

## Goals

The proposed 30 days begin on sponsor approval. The team should give the responsible Medicaid program a calculation it can reproduce and a specific request for records. The estimate covers that initial work. Access to individual claims and the time needed for a full investigation remain unknown.

**By day 10, reproduce the billing change.** Allow eight hours for an analyst to verify all nine monthly counts and servicing identifiers against the original HHS release. Preserve the source locations and the calculation. Resolve any mismatch before relying on the published pattern.

**By day 20, trace the records.** Allow 20 hours for a data steward to work with the authorized data custodian. Identify the contributing state programs or payers, the records they retain and the permissions needed to review them. Record any gap that prevents a reliable match.

**By day 30, deliver a signed recommendation.** Reserve 12 hours for the program integrity lead to review the evidence, identify outstanding questions and estimate the effort for a claim review. If access is blocked, name the missing record and its owner. Keep the lead unresolved until the evidence warrants a different conclusion.

## Tenets

**Treat the two changes separately.** Recovering the servicing identifiers may solve a reporting problem while leaving the volume unexplained. Give each question its own answer and evidence.

**Look for evidence that would clear the biller.** Check corrections, legitimate changes in workload and billing rules in effect at the time. Preserve records that contradict the working theory alongside those that support it.

**Protect the people behind the records.** Keep identifiable claims and treatment notes in the authorized review environment. Use approved references in the case file. Keep patient information, provider identifiers and investigative details out of the repository.

**Act on evidence as it arrives.** The proposed dates govern staff planning. They must never delay an agency’s required investigation or referral. The 97530 walkthrough stopped at a draft request. No one sent it or reviewed private claims.

<!-- page -->

## State of the business

Fraud Buster screened the February 9, 2026 [HHS Medicaid Provider Spending release](https://opendata.hhs.gov/datasets/medicaid-provider-spending/). The file contains approximately 238 million aggregate rows. The analysis evaluated 53,812,792 complete nine-month windows from 2018 through 2023 and kept 7,378 preliminary 2024 flags separate.

### How the screen found the lead

For each billing identifier and service code, Fraud Buster calculates the median monthly line count over six complete months. The median must be positive. Each of the next three months must exceed four times that median and reach at least 100 lines. A missing month breaks the sequence. For 97530, the six counts were 74, 83, 109, 50, 48 and 147. All three later counts cleared the resulting threshold of 314.

The screen flagged 73,466 windows. Grouping consecutive flags for the same biller and code produced 37,694 episodes while preserving every calculation. A biller can appear in several episodes. A billing identifier may represent an organization, so the count of identifiers cannot tell us how many individuals provided care.

### What a stricter rule would miss

The [historical comparison](playbook/THRESHOLDS.md) applies each cutoff to the same data. Raising it from 4× to 6× would reduce the episode count by 56%.

| Cutoff | Flagged windows | Episodes | Distinct billing IDs |
| --- | ---: | ---: | ---: |
| 4× | 73,466 | 37,694 | 16,324 |
| 5× | 46,119 | 24,167 | 11,382 |
| 6× | 31,143 | 16,580 | 8,413 |
| 8× | 16,883 | 9,084 | 5,253 |

The December lead survives at 6×, but [71 of 112 episodes for code 97530](playbook/demo/Case-Worklist-Demo_20261219.md) disappear. Across all codes, [21,167 original episodes disappear](playbook/COMPARISON.md) and 53 split in two. That explains why the net decrease is slightly smaller at 21,114. No independent study has shown whether the smaller queue would improve investigations.

<!-- page -->

## Lessons learned

### A missing identifier can have several causes

The [nine-month history](playbook/EXHIBITS.md) helps distinguish a persistent gap from a sudden break. Of the 3,421 episodes described on page one, 3,082 had no usable servicing identifiers in any month and 338 had mixed coverage. The 97530 lead accounts for the remaining episode. Its first flagged window ended in February 2023. The change began two months earlier.

December is the month of service. The file does not say when someone submitted a claim, when a payer converted the file or which state supplied the data. One published row can combine services from many people. An investigator needs the original submission history to determine where the identifiers disappeared.

### A count of lines cannot establish how much therapy occurred

Code 97530 covers [one-on-one therapeutic activities billed in 15-minute units](https://www.medicaid.gov/resources-for-states/downloads/implementing-sbs-webinar-slides.pdf#page=19). A claim line can carry multiple units. Multiplying 2,439 by 15 would give an unreliable estimate of treatment time. An investigator must compare the units on the underlying claims with the documented care and the payer’s rules for those dates.

Consider a billing system that used to put several units on one line and then began reporting each unit separately. The line count could rise while treatment time stayed constant. Comparing total units and distinct service dates before and after December would test that explanation.

### A source check answers a different question from an investigation

The [24 demonstration cases](EXECUTIVE_BRIEF.md) included 12 selected for extreme growth ratios and 12 for high sustained volume. Reproducing those counts confirms that the software read the source correctly. The examples cannot tell us how often a flag reflects fraud.

A separate [62-packet trial](playbook/THRESHOLD_STUDY.md) found no qualifying historical exclusion evidence and involved no human reviews. Even a valid exclusion match would address eligibility to bill. Establishing what care took place requires service records.

<!-- page -->

## Strategic priorities

### Trace the break from the public file to the payer

The analyst should preserve the nine months of source rows, the billing identifier, the service code and the release version in a restricted case file. Ask the HHS data custodian to trace the relevant aggregates to the contributing programs. A provider’s mailing address cannot establish which state supplied a record. If several programs contributed, reconcile each separately.

For June 2022 through February 2023, request the original submissions, file layouts, conversion logs, validation errors and correction history through authorized channels. Compare identifier coverage and line counts at each handoff. Check whether other billers using the same system lost identifiers at the same time.

If the incoming records contain valid identifiers and the converted records omit them, document the first step where they disappear. Have the custodian rerun that step with the corrected mapping. Recalculate the nine monthly totals and show how much of the increase remains.

### Establish what the payer actually paid

If access is approved, the payer analyst should link original claims to replacements, reversals and final decisions. Obtain service dates, billing and servicing identifiers, procedure codes, modifiers, units and payment amounts. Use protected claim and patient keys to distinguish repeated submissions from distinct services.

Separate denied, voided and fully reversed lines from those with a remaining payment. Reconcile differences between the public totals and payer records, including any publication filters. Record what the payer ultimately paid on each sampled line. An amount paid is only a starting point for assessing a possible overpayment.

### Test the services against independent records

Before examining outcomes, draw a random sample of paid lines from each surge month and comparable months before December. Separately select possible duplicates and unusually high unit counts. Record how each line entered the sample. Report the two groups separately so targeted checks cannot inflate the apparent exception rate. Limit findings to the records examined unless a valid sampling design supports a broader estimate.

<!-- page -->

### Determine what the evidence supports

An authorized clinical reviewer should match each sampled service to a dated treatment note, clinician, documented minutes and any required authorization. Compare those details with scheduling records and the payer’s billing rules. A scheduling conflict warrants checking corrected dates, covering clinicians and resubmissions. A missing note alone leaves the service unverified.

**If reporting explains the change,** retain the corrected counts and the evidence that reconciles them. Close only the questions the correction answers. If records are unavailable or contradictory, record the gap, assign an owner and keep the remaining questions open.

**If billing errors remain,** list the affected lines, the applicable rule, the net paid amount and the amount the payer determines was allowable. Have a second reviewer check each difference. Report the number examined, the number unsupported and the verified payment differences separately. An overpayment alone cannot establish intent.

**If the evidence suggests deliberate misrepresentation,** preserve original records and logs of who changed them and when. Investigators should look for evidence such as falsified notes or repeated billing for canceled sessions after documented warnings. Neither has been observed here. The [Medicaid definition of fraud](https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-C/part-455/section-455.2) addresses deliberate deception and knowledge that it could produce an unauthorized benefit.

### When to refer a concern for investigation

The state Medicaid agency must conduct a [preliminary investigation](https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-C/part-455/subpart-A/section-455.14) when it receives a fraud or abuse complaint or identifies questionable practices. If its findings give reason to believe provider fraud or abuse occurred, the agency must follow the [applicable referral or full investigation process](https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-C/part-455/subpart-A/section-455.15), including referral to the state Medicaid Fraud Control Unit when required. Send the evidence, contrary findings and open questions through authorized channels. A referral does not establish fraud.

**Recommendation.** Assign a program integrity lead to the 97530 review and approve the proposed 40 hours. Ask the lead to report where the identifiers disappeared and whether the available evidence supports a review of paid services. Only a subsequent investigation can resolve suspected fraud. Fraud Buster is independent of HHS and CMS.
