# Fiscal Sentry detection and review design

Fiscal Sentry produces explainable signals that help an analyst decide what to investigate. A signal records a measurable pattern, its qualified population, and evidence. A case records the human review of one or more signals. Source quality, anomaly magnitude, eligibility reconciliation, and review outcomes remain distinguishable throughout the workflow.

## Rule registry

Every rule version declares: identifier and purpose, source datasets and provider roles, required capabilities, source/reference window, cohort filters, required field coverage, minimum sample size, parameters, missingness policy, scoring/priority method, output schema, evidence calculations, expected benign explanations, and conditions requiring additional records.

Changes to filters, thresholds or prerequisites create a new immutable rule/configuration version. Reviewers can compare candidate sets across versions. A run stores all resolved inputs, not just the rule name.

Each rule returns `completed_with_signals`, `completed_without_signals`, `not_evaluable`, `blocked`, or `failed`. A rule can produce signals for a qualified cohort while recording not-evaluable counts for excluded subjects. A blocked or failed population must not disappear into the “no findings” total.

## Initial screens

| Screen | Current use | Output interpretation | Activation requirement |
|---|---|---|---|
| Source amount/code anomalies | Dataset diagnostics | Source reconciliation issue | Verified artifact and preserved values |
| Persistent utilization growth | Same billing-NPI/HCPCS history | Unusual observed claim-line activity | Valid counts, source-grain checks, usable NPI and consecutive observed months |
| Provider status reconciliation | Compare observed activity to dated enrollment or Medicare actions | Status question requiring program and date confirmation | Exact usable identity, interpretable intervals and disclosed snapshot scope |
| NDC relationship concentration | Known billing/prescribing pairs | Change in observed counterparties | Validated products, both roles present, explicit coverage and adequate history |
| Paid-per-line comparisons | Future qualified cohort | Economic anomaly after peer/context validation | Reconciled amounts and adequate comparable peers; missing state/payer/units context may block it |
| Clinical waste, upcoding or duplicate services | Future module | Claim or clinical review lead | Appropriately authorized claim-level and clinical/policy context |

### Persistent growth pilot

For a billing NPI and HCPCS code, aggregate released claim-line counts across servicing NPIs after source-grain validation. Use six consecutive observed calendar months to freeze a positive baseline median. Score the next three consecutive observed months. A proposed initial screen requires each of those three months to exceed four times the baseline median and contain at least 100 lines. Missing months invalidate that particular evaluation window; they are not zeros. A zero or undefined baseline is not evaluable under this rule.

These are pilot thresholds for sensitivity analysis, not validated fraud cutoffs. Expose the nine-month window, exact counts, median, ratios, source cells and exclusions. Compare year-over-year history where available, and flag preliminary 2024 data. Allow a reviewer to record expansions, acquisitions, coding changes, reporting changes, seasonality, and other explanations.

This first screen is count-based because payment values remain unresolved. The earlier investigation plan's proposed monetary exposure threshold can be activated only for a separately approved monetary cohort. Claim lines do not establish unique claims, distinct people, hours worked, units billed, or medical necessity.

### Status reconciliation pilot

For each source-role NPI, list interpretable overlapping enrollment segments and relevant dated actions without expanding the source-cell grain. Return known overlap, no public match, conflicting statuses, boundary ambiguity, unusable identity, or insufficient history. Preserve program and enrollment scope and any later action date.

A provider absent from the public enrollment file remains unknown. A Medicare action is a separate program context from a Medicaid spending observation. A match should provide the analyst with a dated reconciliation exhibit and evidence needed, rather than an automatic improper-payment amount.

### Relationship pilot

Compute known provider-pair edges and claim-line concentration after identifier and product qualification. Each prescriber window records the proportion of source cells/lines with usable counterparties and the portion removed for invalid product or value rules. Concentration refers to the known subset; it cannot fill the 65.85% of NDC cells with missing prescribing identifiers.

Show changes over observed months, organizational entity types and stable versus new counterparties. Edges support exploration of co-occurring provider roles. Ownership, referrals, kickbacks, or shared individual patients require corroborating data that these files do not contain.

## Optional statistical models

Compare a small number of established PyOD or scikit-learn detectors with the rule baseline on a qualified feature matrix. Input rows should be provider/cohort observations, not unfiltered source cells. Split evaluations by time; fit normalization, missingness handling and model parameters on training data only. Store data snapshots, random seed, dependency lock, feature order, model artifact and hash.

The 2026 revocation snapshot must not be injected as if it were known during a 2018 prediction. Historical enforcement examples need dated identity and activity evidence; later actions are follow-up context. Labels from case review are analyst dispositions until supported by an appropriate reference standard.

Require an explanation contract even for unsupervised models: which observations and features are unusual, comparison cohort, expected range, missingness, sensitivity to changed features, and alternative causes. Use `anomaly_score` rather than `fraud_probability`. Unsupervised outlier probabilities from a library are not validated probabilities of criminal conduct.

Model promotion requires improved actionable-lead yield or a documented new review capability, stable results under relevant variations, a tractable review burden and preserved evidence. No automatic model promotion follows from high in-sample scores.

## Signal and evidence contracts

A signal includes these fields:

| Field group | Required information |
|---|---|
| Identity | Signal ID, lead-family ID, subject NPI and role, subject identity status |
| Versions | Source revision set, analytical snapshot, rule/config/model version, run ID |
| Window and scope | Observation interval, code/cohort, program context, eligibility result |
| Trigger | Reason code, observed value, baseline/comparison, threshold, persistence and sample size |
| Quality | Prerequisites, missingness, exclusions, coverage and unresolved limitations |
| Priority | Documented priority factors and observed exposure only when qualified |
| Evidence | Immutable evidence-bundle ID/hash and reference to contributing source rows |
| Review guidance | Plausible benign explanations and concrete additional evidence needed |

Signal identity is a hash of canonicalized rule/model version, configuration, cohort snapshot, subject role, service/product and observation window. Lead-family identity groups repeat questions across releases while preserving separate signal instances. Do not merge different provider roles or programs merely because they share an NPI.

An evidence bundle contains source manifests and schemas; query/transform Git commit; dependency and policy hashes; contributing row locators and a bounded source-cell extract; exact calculation and comparison values; excluded-population reconciliation; time-series or relationship exhibits; eligibility limitations; and the review event at export time. Record bundle-file hashes in its manifest. Retain the complete row-set reference even when the UI displays only a bounded preview.

A monetary result is `source_amount`, `qualified_observed_exposure`, `benchmark_difference`, or `confirmed_improper_payment` with a supporting review record. The current pipeline can report the first and, after prerequisites, the second. Benchmark differences and confirmed improper payments require their own methods and evidence. Aggregating cells across code families or both spending files does not create an estimated recoverable loss.

## Review lifecycle

```mermaid
stateDiagram-v2
    [*] --> Open
    Open --> Triaged: Analyst accepts for review
    Open --> Closed: Duplicate or explained
    Triaged --> InReview: Assigned analyst starts
    InReview --> Closed: Disposition recorded
    InReview --> ReadyForExternalReview: Second review and evidence frozen
    ReadyForExternalReview --> InReview: More evidence required
    ReadyForExternalReview --> Closed: Final disposition recorded
    Closed --> InReview: Authorized reopening with reason
```

State and disposition are separate. Closure can be explained, data defect, insufficient evidence, or supported concern requiring further investigation. Notes can be added without changing state. Reopening records the reason and prior disposition. An external-review state records readiness; it does not send a referral.

Assignment, notes, reviewer approval, dispositions and exports use authenticated actor identity and expected case version. Store append-only review events with before/after state and reasons. Material analyst assertions link to an evidence item or an identified external source. New analytics runs can add related signals but cannot rewrite a case's earlier decision.

## Evaluation

Start with 20–30 candidates across screens, random unflagged controls and borderline examples. A data analyst and program-integrity reviewer independently assess them, then resolve disagreement. Record supported concern, explained pattern, data defect or unresolved outcome, along with time spent and evidence gaps.

Report actionable-lead yield, data-defect burden, reviewer agreement, review time, selection thresholds, cohort coverage and changes in results under alternate thresholds. Avoid claiming recall or false-negative rates without an adequate reference standard. Sampling and privacy suppression mean evaluation applies to observed qualified populations.

The review workspace should make every result reproducible from its original snapshot and let a reviewer explain why a lead was raised or closed. That is the acceptance criterion before adding more complex detectors.
