# Epic 13 verification

`feat/epic13` starts from main `b0df86016f0dc57f7db2bb0a2fb2cc55f6d851da` after Epic 12 PR #66 merged.

## Story 13.1 / #38

`build_edges(input_manifest, context)` consumes the complete original NDC publisher Parquet, pinned reviewed adapter/normalization policy, an immutable dated product-reference JSON artifact, explicit source-cell qualification policy and sealed `RunContext`. A reference declares reviewer/evidence, raw-exact semantics, observation date, fixture restriction and nonoverlapping product intervals. No NDC zero padding, hyphen conversion or implied product interpretation occurs. Missing or unknown mappings block the cohort. A product interpretation must cover the entire activity month; a midmonth boundary cannot qualify the whole month.

Outputs contain monthly prescribing/billing/product/raw-NDC edges, exact known-subset concentration, coverage for both provider-role projections and complete physical source lineage. The numerator/denominator are qualified released lines for the same prescriber/raw-code/product/month. Missing, placeholder and invalid counterparties enter coverage without dummy entities. Rows lacking both usable roles remain unassigned coverage. Beneficiary counts stay in original source cells and are not summed; amounts remain pinned source diagnostics and are absent from edge metrics. Normalized duplicate source grains block interpretation rather than double counting.

The builder validates source revision/hash/adapter/schema, observation dates, complete row and byte budgets, distinct resolved input/config/policy/reference identities, foundation checks and run ownership. It publishes content-addressed edge Parquet and lineage JSON artifacts, with a sealed completion manifest. Source and reference observation dates remain distinct and do not assert earlier knowledge.

Acceptance R04: fictional February 2020 product `00123456789` maps exactly to a dated synthetic product. A known role pair contributes 12 lines; 24 lines with an unusable billing counterparty remain unknown coverage, with exact unknown fraction 24/36. The mirrored missing-prescribing fixture retains the same 24 lines in billing coverage. Known-subset zero denominators are not evaluable. Leading zeros, original beneficiary counts and physical locators survive. Unreviewed/unknown/out-of-date mappings, partial-month interpretations, normalized duplicates and corrupt source artifacts fail visibly.

Verification: initial missing interface followed by eight behavioral RED failures before implementation; additional boundary, duplicate and missing-prescribing regressions observed RED before GREEN. Focused plus affected predecessor normalization/quality/monthly checks: 132 passed, new module branch-aware coverage **88.46%**. Baseline predecessor checks: 133 passed.

## Rulings I made

1. Reuse the clean dedicated checkout and create the requested branch from updated main. Cost: concurrent branch work needs another checkout.
