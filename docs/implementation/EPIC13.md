# Epic 13 verification

`feat/epic13` starts from main `b0df86016f0dc57f7db2bb0a2fb2cc55f6d851da` after Epic 12 PR #66 merged.

## Story 13.1 / #38

`build_edges(input_manifest, context)` consumes the complete original NDC publisher Parquet, pinned reviewed adapter/normalization policy, an immutable dated product-reference JSON artifact, explicit source-cell qualification policy and sealed `RunContext`. A reference declares reviewer/evidence, raw-exact semantics, observation date, fixture restriction and nonoverlapping product intervals. No NDC zero padding, hyphen conversion or implied product interpretation occurs. Missing or unknown mappings block the cohort. A product interpretation must cover the entire activity month; a midmonth boundary cannot qualify the whole month.

Outputs contain monthly prescribing/billing/product/raw-NDC edges, exact known-subset concentration, coverage for both provider-role projections and complete physical source lineage. The numerator/denominator are qualified released lines for the same prescriber/raw-code/product/month. Missing, placeholder and invalid counterparties enter coverage without dummy entities. Rows lacking both usable roles remain unassigned coverage. Beneficiary counts stay in original source cells and are not summed; amounts remain pinned source diagnostics and are absent from edge metrics. Normalized duplicate source grains block interpretation rather than double counting.

The builder validates source revision/hash/adapter/schema, observation dates, complete row and byte budgets, distinct resolved input/config/policy/reference identities, foundation checks and run ownership. It publishes content-addressed edge Parquet and lineage JSON artifacts, with a sealed completion manifest. Source and reference observation dates remain distinct and do not assert earlier knowledge.

Acceptance R04: fictional February 2020 product `00123456789` maps exactly to a dated synthetic product. A known role pair contributes 12 lines; 24 lines with an unusable billing counterparty remain unknown coverage, with exact unknown fraction 24/36. The mirrored missing-prescribing fixture retains the same 24 lines in billing coverage. Known-subset zero denominators are not evaluable. Leading zeros, original beneficiary counts and physical locators survive. Unreviewed/unknown/out-of-date mappings, partial-month interpretations, normalized duplicates and corrupt source artifacts fail visibly.

Verification: initial missing interface followed by eight behavioral RED failures before implementation; additional boundary, duplicate and missing-prescribing regressions observed RED before GREEN. Focused plus affected predecessor normalization/quality/monthly checks: 132 passed, new module branch-aware coverage **88.46%**. Baseline predecessor checks: 133 passed.

## Story 13.2 / #39

Migration 007 indexes immutable NDC relationship snapshots separately from HCPCS case evidence. Publication independently rebuilds and verifies the sealed edge artifacts against the registered source revision before indexing; retries preserve the first snapshot and conflicting semantics fail visibly. Read authorization requires both prescribing and billing scopes before querying verified Parquet through the bounded DuckDB worker.

`select_neighborhood(snapshot_id, subject, limits)` filters the role-aware subject, exact raw NDC and month range in SQL before selecting counterparties. Maximum requests are 100 nodes and 500 edges. Ranking, identities and hidden counts are deterministic. Truncation preserves the original full qualified known-subset denominator. Disconnected subjects retain an explicit root and coverage; corrupt evidence returns an integrity failure rather than a clean graph.

The Providers screen has an independent relationship snapshot selector, explicit bounded search and expansion, Cytoscape rendering and an accessible table. Labels describe observed role co-occurrence without implying ownership or misconduct. Unknown role coverage and source/reference observation dates remain visible. NDC-only authorized analysts can use this screen without an HCPCS snapshot.

Acceptance R04/O02: 105 fictional counterparties produce 100 displayed nodes, 99 edges and six hidden nodes/edges at default limits. The known denominator remains 6,720 lines and 24 unknown billing-counterparty lines remain visible. Explicit billing-role expansion returns two nodes and one edge. Retry, changed revision, role authorization, disconnected selection, invalid limits, capacity failure and corrupt evidence fixtures pass. The real browser renders Cytoscape and exercises the table and expansion.

Verification: backend import and behavioral RED fixtures preceded implementation; viewer and NDC-only navigation regressions also failed before their fixes. Focused backend: 8 passed, branch-aware coverage 94.94% (publication 91%, neighborhood 100%). Full Python suite: 636 passed, 92.15% branch-aware coverage. Frontend: 67 passed with every source file meeting its 80% gates; RelationshipGraph statements 90.74%, branches 94.11%, functions 83.33%, lines 95.65%. TypeScript/Vite build passes. Playwright: 7 passed, including predecessor case/export/reference workflows.

Live product interpretation remains blocked pending reviewed dated source/product mappings. Synthetic qualification does not establish full-source performance; that gate belongs to iteration 15. This exploration creates no R003 allegation thresholds or case attachments.

## Final review and delivery

A fresh read-only whole-branch reviewer found one Important P2 and no Critical/Minor findings or declined judgments. With a one-node bound, all edges were hidden and the API incorrectly called the subject disconnected. The new `test_connected_subject_with_all_edges_hidden_is_not_disconnected` failed on that false status, then passed after deriving disconnection from the full scoped edge count. A viewer regression confirms fully hidden known edges retain their truncation label without claiming no known edges.

Final verification after the fix: Python **636 passed**, branch-aware coverage **92.15%**; focused publication/neighborhood **8 passed**, **94.94%**; frontend **67 passed**, all per-file 80% gates passed; TypeScript/Vite build passed; Playwright **7 passed** in 13.5 seconds. The build reports its large-chunk advisory (795.72 kB before gzip). Locked Python dependencies: 111 compatible packages.

Story commits: #38 `a0c8a5b`, #39 `144c52e`. Both were pushed individually. Final review fix: `16b0bc5`. [PR #67](https://github.com/tauliang/fiscal-sentry/pull/67) targets `main` from `feat/epic13` and closes #37/#38/#39. GitHub Actions run [37134242961](https://github.com/tauliang/fiscal-sentry/actions/runs/37134242961) failed before running any steps: its annotation states recent account payments failed or the spending limit must be increased. This is an external CI blocker; local verification above succeeded.

## Rulings I made

1. Reuse the clean dedicated checkout and create the requested branch from updated main. Cost: concurrent branch work needs another checkout.

2. Publish NDC exploration snapshots separately from sealed R001 HCPCS case snapshots. Cost: an explicit relationship snapshot selector is required; case attachment stays outside this exploration feature.
