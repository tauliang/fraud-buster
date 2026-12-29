# Detection engine, rules and evidence

## Rule interface and versioning

A rule receives immutable feature/identity snapshots and a resolved configuration. It emits evaluation records and candidate signals, then an independent evidence packager verifies candidates before publication. The logical interface is `evaluate(context, qualified_features) -> evaluations, candidates`; it does not write cases or change policy.

A registry entry declares rule ID/version, implementation commit, feature contract, required capabilities, subject grain, comparison cohort, observation windows, parameters, missingness behavior, minimum history, evidence calculation, priority factors, benign explanations and additional evidence needed. Runtime configuration is schema-validated and hashed. Unknown parameters are rejected. A threshold/filter change makes a new configuration identity.

| Evaluation outcome | Meaning |
|---|---|
| `completed_with_signals` | Eligible population evaluated; one or more triggers |
| `completed_without_signals` | Eligible population evaluated; no triggers |
| `not_evaluable` | Subject/window lacks required observations or denominator |
| `blocked` | Required capability/reference policy unavailable |
| `failed` | Engine/calculation failure; results incomplete |

Store evaluation unit and counts. For growth, the unit is subject/code/end-month window. Eligible triggered plus eligible nontriggered plus not-evaluable units must equal the enumerated unit population. Blocked rule/cohort evaluations have their own scope ledger; do not fabricate subject counts when the prerequisite prevents enumeration.

## R001 persistent released-line growth

Subject: structurally usable billing NPI and HCPCS code. Input: monthly sum of released line counts across servicing NPIs, from qualified source cells with resolved duplicate-grain interpretation. Beneficiary counts are not aggregated.

For an end month `t`, baseline is months `t-8` through `t-3`, and scoring is `t-2` through `t`. Enumerate end months within the source coverage for each observed subject/code; absent months remain absent. Require all nine calendar months observed and qualified. Compute the six-month median as the exact mean of the two central integer counts. Require median > 0. Trigger only when each scoring month satisfies `lines > 4 * baseline_median` and `lines >= 100`. The first comparison is strictly greater, not greater-or-equal.

Example: baseline `[20, 22, 24, 26, 28, 30]` has median 25. Scoring `[101, 120, 150]` triggers; `[100, 120, 150]` fails because 100 is not greater than 100. Removing a baseline month yields not-evaluable; it does not yield a zero or a shorter median.

Include baseline/scoring counts, median, exact ratios, input cell counts, row sets, qualification policy and missingness. If annual history exists, display seasonality comparison without using it as an unversioned hidden veto. Mark preliminary 2024 observations. Ratios use exact decimal calculations and an explicit display-rounding rule; rounded values never determine the trigger.

Initial queue ordering is persistence (three qualified months for this rule), then minimum scoring-to-baseline ratio descending, then total scoring lines descending, then signal ID. No payment-based ranking is permitted for an unqualified amount cohort. Overlapping triggered windows produce distinct signals in the same lead family; the queue can visually group them but preserves every instance and lets the analyst choose case attachment.

## R002 status reconciliation

For each source-role NPI/month, emit a dated exhibit of matching interpretable enrollment and program actions. Separate temporal result, program-scope result and reference-history completeness. A known overlap is contextual evidence; no public match is unknown. Medicare actions are contextual to Medicaid activity and cannot alone create an improper-payment estimate.

Create review leads for configurable reconciliation categories, such as contradictory interpretable enrollment statuses or a contemporaneous Medicare action requiring program confirmation. The selected categories and priority are versioned. Do not create a fraud lead solely from absence in a partial reference. Boundary ambiguity is shown as a question with monthly counts, not an allocated after-action amount. Later actions remain context and do not trigger a contemporaneous screen.

Before activation, maintain a reviewed mapping of source status strings to interpretability categories. Unmapped values return insufficient history/context. A label containing “active” is not interpreted with a substring rule. Include all relevant matched locators and scope descriptions.

## R003 relationship exploration

Enable only for validated product/code cohorts with both required provider roles usable. Group edges by role pair, product/month and snapshot. For a prescriber, concentration is known lines to a billing counterparty divided by all qualified known-counterparty lines for that same cohort/window. Report separately the fraction of otherwise usable product lines whose counterparty is unknown. Do not extrapolate concentration to the missing subset.

The first implementation provides exploration rather than a default allegation threshold. A later detection configuration must specify consecutive observed windows, minimum known lines, minimum counterparty coverage, reference entity context and a reviewed concentration-change threshold. Graph edges mean observed role co-occurrence, not ownership, referral, kickbacks or shared patients.

## Optional models

Use the libraries in [the open-source assessment](../architecture/OPEN_SOURCE_TOOLS.md) only after deterministic rules and reviewed fixtures work. A model artifact records training and scoring snapshot IDs, chronological split, feature order/types, imputation/scaling fit state, seed, hyperparameters, engine/lock versions and artifact hash. Apply training-fitted transforms to the holdout. Reject feature order/schema drift.

Compare yield and review burden at a fixed candidate budget against rules. Evaluate alternate thresholds and subgroup coverage. Review outcomes remain analyst dispositions; they are not confirmed fraud labels. Do not backdate knowledge from the 2026 action snapshot. Scores are `anomaly_score`, accompanied by unusual-feature/cohort explanations, never unvalidated `fraud_probability`.

## Candidate and evidence contracts

A candidate includes immutable subject/role, source and feature snapshots, rule/config version, cohort, observation interval, eligibility, reason codes, trigger values, priority factors and complete input row-set references. No candidate is visible as a published signal until its trigger can be recomputed from frozen inputs.

Evidence bundle layout:

```text
bundle/<bundle-id>/
  manifest.json
  inputs/source-manifests.json
  inputs/contracts-and-policies.json
  lineage/contributing-rows.parquet
  exhibits/time-series.json
  exhibits/source-preview.parquet
  calculations/trigger.json
  quality/population-ledger.json
  reproduction/run-context.json
```

The completion manifest hashes every payload file and lists bytes, schema versions and truncation indicators. Hash the canonical manifest payload excluding its own hash/signature fields to obtain bundle ID; store that hash in the catalog. A separately hashed manifest-file artifact avoids self-referential hashing. Large complete row sets may be immutable referenced artifacts rather than copied per bundle; include their hashes and retention references.

Source preview is capped at 1,000 rows in the pilot and clearly labeled; the full lineage reference remains intact. Packaging must recompute the exact trigger, confirm exclusions, verify locators against original files and preserve unresolved interpretation. A bundle failure blocks that candidate's publication and makes the incomplete evaluation visible.

A case export is a distinct artifact: frozen analytical bundles plus case events through a pinned sequence/version and external-source references. Exporting must not mutate the original analytical bundle. External assertions carry citation, retrieval date and supplied-document hash when available.

### Iteration 07 executable boundary

The local `evaluate_rule_snapshot` consumer requires the pinned feature manifest hash, original feature run context, sealed count capability, complete quality ledger and resolved rule. Rule implementation provenance is independent of the feature transform commit, so a new rule can evaluate an existing feature snapshot. Each observed subject/code is enumerated across the monthly asset's observed coverage, including ends without nine months of history; those units remain `not_evaluable`. This coverage is observed public-release coverage, not a claim that absent source months contain zero activity. A bounded `max_units` rejects excessive enumeration before producing units. Corrupt artifacts or lineage fail the entire evaluation with unknown counts and no partial candidates. Candidates remain unpublished until the evidence/publication iteration.

Exact fractions drive comparisons and queue ordering. Displays use fixed decimal places and integer half-up rounding. Lead families bind the rule family, billing subject, program, HCPCS and cohort; signal identities additionally bind the rule/configuration, source snapshot/scope and window.

### Iteration 13 product and coverage boundary

The NDC edge builder requires an immutable dated reviewed raw-exact product mapping covering the entire service month. Unknown semantics, unreviewed or partial-month mappings and duplicate normalized source grains block interpretation. Exact raw codes remain in the product cohort; no representations are silently combined. Known-subset concentration belongs to the prescriber/raw-code/product/month and retains its full qualified denominator. Billing and prescribing projections separately retain unknown counterparties in coverage, without dummy graph entities. Rows with neither usable role remain unassigned source coverage. Original beneficiary counts and monetary values remain source-cell diagnostics and are never summed into graph metrics.

### Iteration 17 experiment boundary (version 1)

Experiments consume immutable JSON feature snapshots and verified contributing-row-set manifests in the existing `Scope`; snapshot identity is its byte hash. Only explicit count-kind features enter a selected ordered float64 schema. Later-action and review-outcome features are excluded. Chronological nonoverlapping training/holdout observations and identical scope/schema are mandatory. Fixture median imputation/scaling, seeded scikit-learn Isolation Forest and PyOD HBOS are separately locked from ingestion. HBOS scoring uses training-fitted bins. Hashed model and JSON report artifacts retain fitted transforms, seed, config/implementation/policy/lock versions, split, complete holdout IDs, subgroup context and standardized-deviation explanations.

Live qualification remains blocked. Outputs are experimental scores, never probabilities, and have no publication or case mutation path. Optional dependency versions and the lock hash are verified at execution; model pickle artifacts are output-only. Admission bounds constrain fixture workloads; hard runtime enforcement belongs to a future supervised live adapter. See the [experiment runbook](../runbooks/models.md).

Fixed-budget comparison version 1 consumes immutable rule/model selections and independent review JSON. Model selections reverify the experiment, training/holdout inputs, scored population and row sets; rank descending anomaly score with ID tie-breaks. Rules supply a reviewed fixture selection with identical holdout population, subgroup/lineage, scope, budget and protocol hash. Both selections preserve all eligible population IDs. Caller-specified threshold scenarios filter model scores at the same maximum budget, with no default business threshold. Selection and review mismatches are rejected.

Metrics report actionable-review yield, data-defect fraction, minutes per candidate and selected/eligible subgroup coverage, plus every threshold scenario. Empty scenarios have observed zero selected counts/coverage but unknown yield and burden. Missing credible, independent, complete reviews leave metrics unknown. Reviews are analyst dispositions, not fraud labels. Explicit reviewed burden limits and sensitivity acknowledgement govern recommendation; improved yield or a recorded new-capability justification is required. Manual decisions pin all selection/review-policy inputs and become stale after a change. Fixture decisions never allow live promotion. Frozen comparison reports preserve exact input references and never update case records or reuse an old analytical version.

The rule selection also requires the existing sealed resolved rule descriptor/configuration (`validate_rule`) and a verified immutable baseline-evaluation artifact containing that complete selection excluding its own artifact reference. Rule ID/version/hash, implementation commit, full parameters and configuration hash therefore enter both selection identity and promotion basis, even when selected IDs do not change. Baseline trigger recomputation remains the operator fixture producer's responsibility. A model with a greater data-defect fraction than actionable-review yield cannot receive a positive promotion recommendation, regardless of permissive caller burden limits; this implements the investigation-evaluation constraint.
