# Iteration 4: Count features and observed edges

Implemented original-cell beneficiary ratios, calendar-aware six-month baselines and three-month scoring windows, exact integer growth thresholds, explicit missing history, and separately labeled 2024 observations. Features contain no monetary amounts or reference-derived misconduct labels. Observed billing/servicing links retain global degree and strength summaries; they establish co-occurrence, not ownership.

The dated exclusion screen matches exact NPI, program, role, and full service-month intervals. Waivers and partial-month boundaries do not trigger this screen. Its candidate records retain independent reference fact IDs and explicitly describe activity context, without claiming prohibited payment or fraud. Source population and reference manifests are retained for original-row reconstruction.

Verification: the new exclusion test failed behaviorally before implementation (zero leads instead of six), then passed. The large-integer threshold test also failed with the previous floating-point comparison. The combined investigation, detection and quality suite passed 145 tests with 94.09% package coverage; the feature module covered 93%, edges and hypotheses 100%. The final feature-only regression passed after adding global summaries.

The complete real HCPCS qualification is still running in external storage. No real-population candidate count or fraud finding is asserted here. The current OIG snapshot has incomplete historical coverage; clinical family mapping and independently reviewed case benchmarks remain unqualified.
