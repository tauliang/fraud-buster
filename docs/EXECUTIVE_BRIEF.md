# Which Medicaid billing changes warrant investigation?

**Decision requested · Updated December 29, 2026**

Authorize a limited retrospective evaluation of Fraud Buster. Name a program integrity sponsor, two independent investigators and a data steward who can determine which records the team may use. Keep provider outreach, payment actions and referrals outside this evaluation.

The [five-minute demo](demo/Fraud-Buster.mp4) follows one Medicaid account from a G0463 alert to a draft records request and verified case export. [Read the transcript](demo/Transcript.md) or [check the monthly counts](demo/README.md#reproduce-the-count-check).

Fraud Buster connects two parts of the [CMS Medicaid and CHIP program integrity framework](https://www.cms.gov/medicare/medicare-medicaid-coordination/program-integrity-pillars-medicaid-childrens-health-insurance-program-chip). Analysts can use billing data to identify unusual changes and then prepare a targeted review. The proposed test is whether investigators can reach a defensible decision about follow-up faster than they do today.

[Watch the original 24-case walkthrough](https://github.com/tauliang/fraud-buster/pull/94#case-worklist-demo) · [Inspect the screening rule](../src/fraud_buster/investigations/hypotheses.py) · [Check the case history and export tests](implementation/EPIC93.md#verification-status)

## Which questions warrant follow-up?

| Observation | What investigators should check |
| --- | --- |
| [G0463](evidence/real-data-demo-validation.md) reached 4,444 published lines in September 2024, 12.08× the March–August median of 368. The 2024 counts are preliminary. | Compare rosters, site changes, claims and visit logs. Did a new site or consolidated billing explain the change? |
| [97530 and 97110](automation/demo/README.md#historical-evidence) rose together. Across the two codes, 5,315 of 5,363 lines lacked a servicing identifier. | Trace missing identifiers through the reporting process. Separately compare billed units with treatment records. A reporting fix could leave the volume question open. |
| [Eleven OIG leads](automation/demo/oig-deep-dive/Acceptance.md) matched historical identifiers after exclusion dates. | For O06, test whether a reporting join duplicated dental lines. For O03, verify who could bill through the account on each service date. A matching identifier alone cannot resolve either question. |

These are separate investigations. In the [four-file demonstration](runbooks/real-data-demo.md), the screen retains four flagged pairs and four unflagged controls. Only the flagged pairs appear in the lead queue. The original 24-case worklist and the OIG replay use different inputs. None of these selected samples can estimate the prevalence of fraud.

## How to read the example

A separate example from the original worklist shows an abrupt increase in one provider’s counts for service code **T1021**. The screen compares that provider with its own history for the same code.

![Nine monthly counts from September 2021 through May 2022. All three months after February exceed four times the baseline median.](evidence/t1021-growth.svg)

| Period | Released claim lines by month |
| --- | --- |
| September 2021 – February 2022 | 12,722 · 14,964 · 15,016 · 15,616 · 12,879 · 12,269 |
| March – May 2022 | 85,687 · 99,371 · 95,899 |

The middle two baseline values average to **13,921.5**. The rule requires a complete nine months and at least 100 lines in each of the final three months. Each must also exceed four times the baseline median, here **55,686**. Even the lowest month cleared that threshold at **6.16 times** the median.

Among 87 other billing identifiers with a complete history for the same code and dates, none exceeded four times its own median for all three months. Another 98 lacked a complete history. The comparison does not adjust for geography, patient mix or reporting practices. The [recording at 06:10](https://github.com/tauliang/fraud-buster/pull/94#case-worklist-demo) shows this separate comparison.

| Explanation to test | Evidence that would help resolve it |
| --- | --- |
| A payer changed the reporting unit or bundled services differently. | Check effective dates in the billing guidance and compare units on original and adjusted claims. |
| An organization added patients or consolidated billing. | Check enrollment changes, rendering providers, service authorizations and dated encounter records. |
| The increase remains unexplained. | Identify the payer and reconcile final paid, denied, adjusted and reversed lines before considering further review. |

A released line count cannot tell us how many hours someone worked, whether a service occurred or what a payer ultimately paid. A reviewer can leave the case unresolved and preserve the evidence for the next investigator.

## What has been verified

1. **Source integrity.** The [February 9, 2026 HHS release](https://opendata.hhs.gov/datasets/medicaid-provider-spending/) contains 238,015,729 Medicaid spending aggregates by procedure code. The [source manifest](evidence/hhs-source-manifest.json) identifies the exact file. The [qualification record](investigations/tryharder/README.md#verified-population) accounts for 229,765,307 retained rows, 7,875,538 rows with unusable billing identifiers and 374,884 rows with unsupported codes.
2. **Screening.** The [2018–2023 analysis](implementation/1210_ACCEPTANCE.md#real-source-execution) found 73,466 qualifying windows across 16,324 billing National Provider Identifiers (NPIs). Windows can overlap. Preliminary 2024 results stayed separate. The screen can miss patterns where reporting is incomplete.
3. **Selection.** One ranking took 12 examples with the largest sustained ratios. Another took 12 with the highest sustained volume among baselines of at least 100 lines. Each ranking kept one window per billing NPI and used the smallest of the three final monthly counts. These 24 examples illustrate the workflow. Selection by extremes prevents estimating population accuracy.
4. **Case integrity.** The [intake](runbooks/SCREENING_INTAKE.md) checked all 24 calculations against publisher rows. [Reimporting the same inputs](implementation/EPIC93.md#verification-status) preserved 24 cases and 42 events. An export retains the authorized evidence and review state as they stood when requested. Draft requests send nothing. Demo accounts cannot complete [independent review](design/INDEPENDENT_REVIEW_AUTHORITY.md).

**No independent human review rounds have been completed for these leads.** We have no confirmed fraud, loss or savings estimate. The team selected the 24 cases using the two count rankings described above.

The [original network analysis](implementation/1210_ACCEPTANCE.md#current-full-data-attempt) stopped when 10,335 nodes exceeded its 10,000-node limit. A [separate engineering replay](intelligence/NETWORK.md) processed that neighborhood. The broader analysis remains incomplete. No evidence ties the network to the therapy case or establishes coordinated activity.

## How to decide whether to proceed

| Owner | Proposed evaluation |
| --- | --- |
| Program integrity sponsor | Register the sampling plan, current review process, comparison method and minimum acceptable results before showing cases. Draw 20–30 fresh flagged leads plus unflagged controls and near-threshold examples. Keep the curated demo set out of the test. |
| Data steward | Approve the minimum records needed for reconciliation, access and retention. Record unavailable evidence explicitly. Keep protected records out of the demonstration environment. |
| Two investigators | Review independently with initial opinions concealed from one another. Record the explanation, missing records, time spent and follow-up decision. Preserve disagreement and ask a third reviewer to resolve it. |
| Evaluation lead | Compare median review time with the current process on comparable cases. Report initial agreement, how often both reviewers support follow-up and the proportion unresolved for lack of data. Show counts and denominators separately for leads, controls and borderline cases. Follow-up is a review decision and does not establish fraud. |

**Continue** to a larger study only if reviewers can reconstruct the evidence and the agreed time, agreement and follow-up criteria are met. **Pause** if missing records prevent interpretation, controls perform similarly or access and recovery checks fail. This small evaluation cannot estimate nationwide savings.

Shared deployment requires separate [pilot checks](runbooks/pilot.md), including verified identity and hosting, isolated restore and a full build within four hours with five concurrent users and 95th-percentile lookups within two seconds. [Pilot qualification](https://github.com/tauliang/fraud-buster/issues/43) and [corroborated investigations](https://github.com/tauliang/fraud-buster/issues/77) remain open.

*Fraud Buster is an independent project. No HHS or CMS endorsement is implied. The recordings and internal evidence links require repository access.*
