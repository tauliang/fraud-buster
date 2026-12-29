# Finding substantiated fraud: investigation brainstorm

Date: October 20, 2026. Status: research and proposed direction, not an approved implementation design or new findings. Branch: `feat/tryharder`, created from remote `main` at `d087042406f004193062d7c2c128c7a142733b96`.

## Objective and working assumptions

The requested outcome is to find actual fraud, rather than produce another demonstration of unusual counts. Success means either reproducing an independently established fraud scheme in the available data, with its case evidence, or developing a new, corroborated concern specific enough to justify obtaining the records that could establish or refute it. These are separate outcomes. Recovering a known case is not discovering new fraud.

Working assumptions: use the existing downloaded public HHS data first; raw data stays outside Git; research may use additional public government records. Restricted claims, beneficiary records, EVV and clinical records are not currently available. No provider contact, referral or restricted-data acquisition is part of this brainstorming task. A criminal-fraud conclusion requires evidence beyond an outlier score, including the applicable findings about conduct and knowledge; a payment-policy violation is not automatically intentional fraud.

The product of the first investigation should be a findings report, evidence dossiers, and a complete accounting of what was searched and what could not be tested. Application features are secondary.

## What must change from the demo

The demo selected four count-growth examples from a small screening pool. That demonstrated evidence handling; it did not estimate fraud prevalence or investigate the full population. Its notes and code remain on `demo2`; they are not assumed to be merged into this branch.

The existing local inventory contains 238,015,729 HCPCS cells, 21,515,000 NDC cells, 65,970,112 enrollment segments and 7,547 Medicare revocation records. Full-file profiles already exist in the external workspace. They are data-fitness results, not fraud findings. See `/Users/tau/Documents/Jobs/HHS-Open-Data/reports/INITIAL_REVIEW.md` and `INVESTIGATION_PLAN.md`.

The following constraints change the investigation:

- HCPCS spending is national, monthly billing-NPI × servicing-NPI × code data. It lacks submitting state, individual service dates, beneficiary IDs, claim identifiers, modifiers and service units. Released line counts are not hours, visits or unique claims.
- Monetary fields remain unresolved: prior profiling found extreme source values and NDC placeholders dominating arithmetic totals. Do not rank recoverable dollars or call those values theft. HCPCS and NDC populations may overlap.
- Missing cells are unknown or suppressed. Beneficiary counts cannot be added across source cells to obtain unique people. Release thresholds must follow the pinned publisher method, not an assumed constant copied from the demo.
- Enrollment segments omit an underlying provider-state key; absence, repeated segments and ambiguous statuses cannot establish improper billing. Provider address state is not the submitting state of a spending cell.
- A later Medicare revocation is not a Medicaid prohibition during an earlier month. A current reference snapshot does not reconstruct historical eligibility.

Publisher methodology is preserved in the external workspace's `sources/*.documentation.txt` and schemas. The online [HCPCS catalog](https://opendata.hhs.gov/datasets/medicaid-provider-spending/) is the source entry point.

## Three approaches and their trade-offs

| Approach | What it buys | Main weakness | Decision |
|---|---|---|---|
| Broad unsupervised anomaly ranking | Coverage and candidate discovery without labels | Often ranks size, reporting defects or legitimate growth; weak fraud specificity | Supporting screen, not the core claim |
| Hypothesis-led investigation with independent public corroboration | A named conduct question, dated identity/action evidence and an explicit way to disprove the concern | Historical references and claims context can be incomplete | Recommended starting approach |
| State claims and service-record investigation | Can examine adjudication, duplicate claims, actual service delivery, units and supporting records | Requires legitimate access and program-specific interpretation | Targeted confirmation route; do not pretend it is available now |

Combine the second approach with broad screening coverage. Use the third only for the strongest questions public data cannot resolve. A new model is not the first dependency.

## Prioritized hypotheses

### 1. Activity during an independently verified OIG exclusion interval

**Question:** Does a correctly identified excluded individual or entity appear in a relevant billing, servicing or prescribing role during a historical exclusion interval?

This has a more direct policy basis than an arbitrary growth threshold. OIG explains the effects of exclusions across federally funded health programs, subject to scope and exceptions. That is a stronger reference than treating every Medicare enrollment revocation as a Medicaid ban. [OIG exclusion bulletin](https://oig.hhs.gov/exclusions/special-advisory-bulletin-and-other-guidance/the-effect-of-exclusion-from-participation-in-federal-health-care-programs/)

Screen exact, corroborated identities and each role separately. Establish effective dates, reinstatement, applicable program scope and any waiver. Only fully covered service months enter the stronger screening category; boundary months stay ambiguous. Use existence joins so multiple exclusion/enrollment records cannot multiply source observations.

**What could explain the match:** wrong identity, unrelated role, a waiver, incomplete history, later reinstatement, adjustments, reporting artifacts, or a record that does not establish a paid prohibited service. The public spending month is not a payment date.

**To substantiate:** obtain the authoritative exclusion/action record and relevant state claim/adjudication records, then establish who furnished, ordered or prescribed the service and whether the restriction applied. Suspicious activity is not itself an improper-payment amount or proof of intent.

**Blocking dependency:** current LEIE downloads contain active exclusions and remove reinstated entries. Collect available historical exclusions/reinstatements and disclose missing periods; verify particularly strong matches against underlying records. Do not manufacture 2018–2024 history from today's file. [OIG download guidance](https://www.oig.hhs.gov/exclusions/leie-database-supplement-downloads/), [OIG FAQs](https://oig.hhs.gov/faqs/exclusions-faq/)

### 2. Personal-care or home-care billing inconsistent with delivered services

**Question:** Are sustained utilization changes concentrated in providers for whom independent service records could contradict the billed activity?

Personal care is a defensible first service family: OIG's FY 2024 MFCU report identifies PCS attendants as the provider type with the highest number of fraud convictions. This motivates investigation; it does not make every PCS provider or code suspicious. [OIG annual report](https://oig.hhs.gov/documents/medicaid-fraud-control-units/10367/Medicaid%20Fraud%20Control%20Units%20Annual%20Report%3A%20Fiscal%20Year%202024.pdf)

Using date-appropriate code definitions, screen all observable providers in the chosen family for persistent growth, within-cell lines per released beneficiary, abrupt service-mix changes and known-counterparty concentration. Compare to the provider's prior observed history and an explicitly defined code/month peer distribution. Without reliable specialty, setting and state attribution, national peers provide descriptive context only. Never interpret a line as a fixed unit of time.

**What could explain it:** acquisitions, staffing expansion, payer reporting changes, case-mix differences, code changes, changes in servicing identifiers or recovery from a low baseline.

**To substantiate:** targeted, authorized state claims with final adjudication, applicable unit definitions, approved care plans, EVV where applicable, caregiver schedules/payroll and service documentation. Look for specific contradictions such as overlapping caregiver service times or billed services without supporting visits, while accounting for corrections, exceptions and incomplete feeds. Missing EVV alone is not proof that no service occurred. CMS describes EVV's role for qualifying in-home services. [Medicaid EVV guidance](https://www.medicaid.gov/medicaid/home-community-based-services/home-community-based-services-guidance-additional-resources/electronic-visit-verification)

### 3. Apparent transfer of activity between related provider identities

**Question:** Does activity stop at one provider and rise at another around a documented adverse action, with independently established organizational continuity?

Public aggregates can show matched changes in code mix, observed provider-role relationships and timing. Search full histories, including partial declines, rather than interpreting missing/suppressed cells as closure. Require public corporate, ownership or action records for a substantive relationship. NPPES names, addresses and taxonomy are discovery aids, not proof of common control; shared billing addresses are common.

**What could explain it:** an ordinary acquisition, group reorganization, a billing vendor, agency staffing changes, unrelated providers or suppression.

**To substantiate:** ownership/control and enrollment histories, action scope, contracts and state claims. Distinguish corporate continuity from an allegation of evasion. A current NPI profile is not historical licensing evidence; CMS states NPI issuance does not validate licensure or credentials. [CMS NPI files](https://download.cms.gov/nppes/NPI_Files.html)

### 4. Coordinated pharmacy/prescriber patterns

**Question:** Are unusual, persistent provider-pair and drug patterns corroborated by a documented scheme, identity relationship or applicable restriction?

Only use date-appropriate validated NDC products and observable role identifiers. Profile same-product/month concentration and abrupt relationship changes, with coverage of missing prescribers shown beside every result. Do not extrapolate the known-prescriber subset to the full file. A co-occurrence edge is not a referral, patient overlap or kickback.

**What could explain it:** specialty pharmacy, a large integrated system, centralized billing, product changes or missing counterparties.

**To substantiate:** authorized prescription/dispensing records, actual quantities and days supply, ordering relationships and corroborating case evidence. This is lower priority until product mapping and counterparty coverage are adequate.

### 5. Duplicate services, impossible daily capacity, unbundling and medically unnecessary treatment

These are valuable hypotheses with insufficient fields in the current monthly aggregates. Put them in a precise data-request backlog, not a detector advertised as working. They require combinations of claim IDs and adjustment chains, service dates/times, units, modifiers, diagnoses, beneficiary linkage, coverage policy and clinical records. The monthly files cannot establish two incompatible services on the same patient/day or an individual's daily hours.

## Validate the method against established fraud before claiming discovery

Build a small public-case benchmark, beginning with 10–20 potential cases whose conduct period overlaps 2018–2024. Admit cases only after confirming disposition, role, identity and source observability. Use a final judgment, guilty plea or other appropriately characterized outcome; a charge is an allegation, and a civil settlement may not admit liability. Preserve that distinction in the labels.

For each case, record the exact scheme, conduct interval, disposition, original government/court source, matched NPI evidence and which part of the conduct the monthly public files can actually show. If an exact NPI link is unavailable, keep the case unresolved rather than infer it from a similar name. Do not assume every exclusion was for fraud.

Freeze exploratory cases separately from a held-out group before tuning screens. Maintain two evaluations:

1. Retrospective reconstruction: can the aggregate data reproduce an observable signature of an established scheme? Later public records can explain the case, but this is not prospective prediction.
2. Historical detection simulation: use only information available by each simulated scoring date. Later sanctions and case outcomes are evaluation evidence, not contemporaneous features.

If known schemes are not observable, report why: absent provider, missing/ambiguous identity, suppressed population, irrelevant setting, unavailable time granularity or a genuine screen miss. Do not increase thresholds or alter cohorts until selected cases appear. Report benchmark inclusion and exclusion counts. A small selected case set does not establish population-wide recall.

## Search the population and preserve the denominator

The proposed scan covers all 84 observed spending months and all eligible source cells for each declared screen, not a conveniently selected row group. Start with a complete HCPCS counts pass; other datasets have their own eligibility and coverage accounting. Each provider/code/end-month opportunity is counted once, with overlap handling specified for related service families.

Use streaming Parquet reads or bounded DuckDB partitions, preserving original row group, row offset, source hash and code/reference versions. The current quality ledger and evidence path have bounded in-memory populations: a population-scale scan needs an out-of-core qualification/aggregation design before implementation. Reconcile each partition and their union back to source rows; publish ineligible, ambiguous and failed populations. A truncated scan is an incomplete run, not a clean result.

Audit duplicate public grains before summing. Preserve originals and exclusion reasons; do not silently deduplicate. Use semijoins for reference existence and measure cardinality at every enrichment join. Beneficiary-denominated measures stay at the grain at which beneficiary counts are actually distinct.

Separate primary analysis of 2018–2023 from preliminary 2024 sensitivity results. Control seasonality and common service-family changes. Pandemic-era and code changes should be explicit strata or explanatory context, not silently pooled. Reference coverage must be measured by period and role.

Hold thresholds fixed for the first population run. Use controls drawn reproducibly from unflagged but evaluable provider/service units and borderline candidates in the same scope. Such controls are not known-clean providers. Multiple screens over many windows require reporting the number tested, dependence between windows and the burden of chance findings. Report formal error-rate control only for a statistical test whose assumptions are justified.

## Turn a result into an investigation dossier

A reviewable dossier must state:

- The exact suspected conduct and a specific prediction that could refute it.
- A dated identity chain, program and provider role; match confidence and unresolved identity issues.
- Exact observations and peer/baseline calculations, complete contributing source locators, provenance hashes and code/reference versions.
- Independent corroboration, with a distinction between genuinely independent evidence and two views of the same T-MSIS records.
- Legitimate explanations tested, their evidence, and explanations still unresolved.
- A focused request for the minimum additional records needed, mapped to the question each field answers.
- A disposition: explained, data defect, unresolved, corroborated concern, established historical case, or an appropriately documented confirmed outcome. Record who made the determination and its basis.

Prioritize identity/date reliability, a specific contradiction and independent corroboration before anomaly magnitude. Do not add loosely related flags into a supposed probability of fraud. Report unresolved source amounts separately; do not estimate recoverable loss by multiplying an anomaly score by spending.

## Proposed first investigation and decision points

1. Inventory existing profiles, duplicate-grain coverage and public reference availability. Produce a field-to-hypothesis matrix and explicit gaps; reuse prior work rather than repeat downloads.
2. Assemble and vet the public-case benchmark. Select one service family based on evidence and observability, with PCS/home care the initial recommendation rather than an assumed winning answer.
3. Design a complete HCPCS count scan and dated identity/exclusion reconciliation, including out-of-core quality accounting. Decide the minimum new enrichment needed and qualify each source before use.
4. Run fixed screens across the declared full population; produce coverage and exclusion reports before ranking candidates. This step is proposed work, not completed by this document.
5. Investigate a proposed review budget of 20 top candidates, 10 borderline examples and 10 reproducibly sampled controls. Record explanations and missing evidence. Report rates within each sampled stratum; do not combine them into a population fraud rate.
6. Deliver a report with ranked evidence dossiers, established-case reconstruction results, explained/data-defect cases and precise requests for claims/service evidence. If no concern survives corroboration, report that result and the search limits.

Before detector development, the next design decision is the first service family and whether the first pass is public-data-only or can later use authorized state records. The recommendation is a public-data investigation now, with targeted state-record requirements made explicit. New confirmed fraud cannot be promised from monthly aggregates alone.

## Completion criteria for this brainstorming task

A branch from main; this source-grounded research note; ranked hypotheses with explicit failure/explanation tests; a recommended approach; evidence requirements; and a reviewable first-investigation proposal. No new fraud findings, full-population scan, reference downloads or detector code are claimed here. Runtime tests are not applicable because this task changes documentation only.
