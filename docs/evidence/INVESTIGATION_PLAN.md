# HHS Open Data investigation plan

Prepared October 2, 2026. The goal is to produce reproducible leads for fraud, waste, and abuse review, with evidence sufficient for an analyst to decide what to investigate next. Public aggregates can reveal unusual patterns; they cannot establish intent, medical necessity, services actually delivered, or recoverable overpayments.

## Recommended sequence

Start with data validity, then examine changes within the same provider and service, then add authoritative provider and program information before comparing providers or reviewing eligibility. Keep a data-quality queue separate from the program-integrity queue. This is a local research workspace, not an automated enforcement system.

The first deliverable is the downloaded catalog, verified original data, and descriptive profiles. The next deliverable should be a small set of explainable review leads with supporting time series, exclusions applied, alternative explanations, and the additional evidence needed. Do not begin with a black-box fraud score or a ranking by total spending.

## What the four datasets support

| Dataset | Appropriate first use | Important constraint |
|---|---|---|
| Medicaid spending by HCPCS | Spending, claim-line volume, and changes by billing NPI, servicing NPI, procedure, and month | National monthly aggregates lack submitting state, units, modifiers, diagnoses, beneficiary IDs, and claim IDs |
| Medicaid spending by NDC | Drug-code quality checks and billing-provider/prescriber relationships over time | Placeholder codes dominate raw paid totals; denied claims and managed-care encounters can be included; no quantities, days supply, or rebates |
| Medicaid enrollment segments | Describe state participation and possible enrollment-period inconsistencies | Many segments per NPI; underlying provider-state key is withheld; identifiers and provider types are selected from current source records |
| Medicare revoked providers | Identify historical Medicaid activity worth reconciling with a Medicare enrollment action | February 14, 2026 snapshot, not a complete historical sanctions file; an enrollment action is not a blanket finding about all activities of an NPI |

Sources: [HCPCS](https://opendata.hhs.gov/datasets/medicaid-provider-spending/), [NDC](https://opendata.hhs.gov/datasets/medicaid-provider-spending-ndc/), [enrollment](https://opendata.hhs.gov/datasets/medicaid-provider-enrollment-segments/), [revocations](https://opendata.hhs.gov/datasets/medicare-revoked-providers-and-suppliers/). The downloaded documentation and schemas in `sources/` preserve the reviewed definitions.

## Stage 1 Establish data fitness

1. Preserve release versions, source URLs, file sizes, and publisher SHA-256 checksums. Keep originals unchanged; record derived rules separately.
2. Compare actual columns with published schemas. Profile missing and malformed identifiers, date ranges, nonfinite and negative amounts, suppression thresholds, and count consistency. Test NPI check digits before final entity matching; a syntactically plausible NPI is not proof of a valid enrollment.
3. For drug data, quarantine all-zero, all-eight, and all-nine codes before product analysis. Keep other nonstandard codes in a separate unresolved group. An 11-digit code still needs validation against a date-appropriate drug reference. Do not silently zero-pad ambiguous codes or discard source irregularities from the audit trail.
4. Check implausibly large and repeated paid amounts before any ranking. Initial profiles find single cells above $7 trillion in both spending files; these are source-validation priorities, not verified expenditure or fraud. Retain negative payments for adjustment analysis. Exclude them from positive-rate models explicitly, and reconcile every excluded category back to source totals. Do not call the residual drug total net reimbursement.
5. Check duplicate public-grain rows in spending files. For enrollment, repeated visible rows can reflect omitted source keys: do not assume duplication is erroneous or collapse the raw file.
6. Treat unavailable cells as missing or suppressed, never automatically as zero. Each released spending cell requires at least 12 beneficiaries and 12 claim lines. Beneficiary counts cannot be summed to obtain distinct people across cells.
7. Assess 2024 separately because HHS identifies it as preliminary. Do not add HCPCS and NDC spending: the source claim populations may overlap and cannot be de-duplicated with these fields.

**Exit condition:** a documented quality report, reconciled filter counts and amounts, stable identifiers for the chosen analysis, and a clearly defined usable cohort. A failed quality check routes to data remediation before provider scoring.

## Stage 2 Test targeted hypotheses

The thresholds below are proposed pilot settings, not validated fraud cutoffs. Calibrate them with reviewers and report sensitivity to different settings.

### A Persistent growth in a provider procedure combination

Use HCPCS first. Aggregate claim-line counts and paid amounts to billing NPI, HCPCS, and month, preserving the original servicing-role detail for follow-up. Compare the same provider and procedure over time. Require a baseline of six consecutive observed months, then look for at least three consecutive observed months above four times the baseline median, with at least 100 claim lines and $100,000 paid per flagged month. Compare the same calendar months in the prior year when available. Missing months break continuity; they are not zero-volume observations.

Separate volume growth from paid-per-line growth. Consider provider acquisitions, contract changes, new service lines, reporting corrections, coding changes, and the pandemic. Queue only persistent patterns with sufficient exposure. These aggregates cannot establish excessive units or impossible daily capacity.

### B Unusual paid amount per claim line

Within a single HCPCS or validated NDC and month, calculate paid amount divided by claim-line count. Compare robust log-scale deviations only after forming appropriate peers by provider type, submitting state, and payment arrangement where those variables are available. A provisional screen could use at least 30 peer providers, 100 lines per observation, and a robust deviation above five median absolute deviations, followed by manual review. Use an explicit fallback when the peer dispersion is zero.

The four public files alone cannot provide the required state and payer controls. A nationwide comparison may be an exploratory diagnostic, but is not a reliable overpayment ranking. Paid per line is not price per unit: quantities, dosages, modifiers, and case mix can explain differences. Estimate dollars above a benchmark only after validating comparability; do not label that estimate fraud loss or collectible savings.

### C Concentrated prescriber and billing relationships

After NDC cleaning and product validation, examine each prescriber's share of observed claim lines and spending going to each billing NPI, concentration changes, and coordinated growth across multiple products. Separate individual clinicians from organizations and account for large pharmacy chains, integrated systems, specialty pharmacy arrangements, and reporting entities. An edge in this data is a co-occurring claim relationship, not proof of a referral, kickback, ownership, or shared patients.

### D Enrollment reconciliation

For each usable billing or servicing NPI and service month, classify whether any appropriate enrollment segment overlaps the month. Interpret enrollment statuses from the documented code descriptions; do not assume every segment means active enrollment. Treat invalid NPIs, sentinel dates, conflicting statuses, and ambiguous joins as unresolved.

Use existence checks or collapsed interval dimensions to avoid multiplying spending by multiple segments. Since spending omits the submitting state, absence of an overlapping record is a reconciliation lead, not proof of non-enrollment. Provider address state is not the paying state. Request state-specific claims and enrollment records before making an eligibility conclusion. Current identifier selection also limits historical identity inference.

### E Revocation and exclusion reconciliation

Screen billing, servicing, and prescribing roles separately against known action intervals. Mark months that merely overlap an action date as boundary-ambiguous; full-month overlap is still only a screening condition. Keep actions after December 2024 separate from the 2018–2024 spending window. Use a semijoin or `EXISTS` to prevent duplicate action rows from multiplying claim dollars.

Medicare revocation and Medicaid eligibility require program-specific verification. Do not treat the snapshot as a complete history or infer misconduct from a match. Obtain the underlying action, relevant enrollment, appeal and reinstatement history, and applicable state treatment. The OIG LEIE is a useful additional source, but the current download removes reinstated entries; it cannot reconstruct a complete 2018–2024 exclusion history by itself. [OIG download guidance](https://oig.hhs.gov/exclusions/leie-database-supplement-downloads/)

### F Waste and abuse hypotheses needing additional evidence

Potentially duplicative services, clinically inappropriate care, medically unnecessary utilization, upcoding, unbundling, and drug substitution opportunities require claim-level detail, units, modifiers, diagnosis and clinical context. Register these as future hypotheses rather than pretend the monthly public aggregates can answer them. Beneficiary-level duplicates and individual treatment paths cannot be reconstructed here.

## Stage 3 Add authoritative context

| Source | Purpose | Limitation or next step |
|---|---|---|
| [NPPES Version 2](https://download.cms.gov/nppes/NPI_Files.html) | Resolve NPI entity type, taxonomy, provider names, and practice locations | Use date-appropriate history when possible; current taxonomy and addresses can differ from historical values. NPI issuance does not validate licensure or credentials. |
| [OIG LEIE](https://oig.hhs.gov/exclusions/leie-database-supplement-downloads/) | Corroborate exclusion leads | Current file is not a complete historical ledger. Confirm identity and dates; do not use fuzzy-name matches as final matches. |
| [CMS DQ Atlas](https://www.medicaid.gov/dq-atlas/welcome) and [T-MSIS quality resources](https://www.medicaid.gov/medicaid/data-systems/medicaid-and-chip-business-information-solution/transformed-medicaid-statistical-information-system-t-msis) | Understand known state and field limitations | TAF assessments are contextual evidence; they are not direct validation of this separate public extract. Spending-state absence limits direct application. |
| State Medicaid agencies | Authoritative enrollment, claims, fee schedules, payment policy, and encounter interpretation | Needed to resolve state and date ambiguity and quantify actual payment errors. |
| Date-appropriate NDC and HCPCS reference files | Validate codes and group comparable products or services | Obtain units, packaging, code changes, and service definitions before economic comparisons. |

These enrichment datasets are planned dependencies, not downloaded inputs in this first workspace.

## Stage 4 Review and validate leads

Create separate queues for source-data defects, economic anomalies, and provider-status reconciliation. Within each queue, prioritize corroboration, sustained exposure, data reliability, and reviewer actionability. Do not blend unvalidated indicators into a claimed probability of fraud.

For each lead retain: source release and hash, query version, provider role and identifier, exact contributing cells and months, rule and threshold, peer definition, observed and comparison values, filter and join counts, data-quality flags, plausible alternative explanations, evidence still needed, reviewer, and disposition. Amounts are observed exposure until a qualified review establishes an improper payment.

Begin with 20–30 leads spanning different rules, plus randomly selected unflagged controls and borderline cases. Have a program-integrity reviewer and a data analyst review independently, then resolve disagreements. Record supported, explained, data defect, or unresolved outcomes. Measure actionable-lead yield, data-defect rate, agreement, review time, and stability across threshold changes. Do not report sensitivity or false-negative rates without an adequate reference standard. Historical enforcement examples must be dated and separated from model calibration to avoid hindsight leakage from the 2026 snapshot.

No public accusations, external referrals, or provider contact are part of this workspace setup. Any later referral should include corroborating evidence and qualified review. Do not attempt to infer identities of suppressed beneficiaries.

## Proposed four week pilot

| Period | Work | Reviewable output |
|---|---|---|
| Week 1 | Validate source files, resolve quality rules, define cohorts, obtain enrichment | Data inventory, quality report, exclusion ledger, join coverage and cardinality checks |
| Week 2 | Run persistent-growth and relationship screens; prepare status-reconciliation leads | Reproducible rule results, time-series exhibits, candidate queue with explanations |
| Week 3 | Review 20–30 candidates plus controls; request state or claim evidence | Adjudication log, false-positive explanations, revised thresholds |
| Week 4 | Re-run, assess stability and analyst workload, document remaining gaps | Validated review process and a justified next-data request; no unsupported fraud-loss estimate |

This schedule is a planning estimate. Authoritative historical records and reviewer availability may determine the pace. Keep the scope focused on one service family or drug cohort selected after the quality review.
