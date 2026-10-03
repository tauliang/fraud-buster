# Epic 14 verification

`feat/epic14` starts from merged main `16d2054` (Epic 13 PR #67).

## Story 14.1 / #41

The strict `plan_backfill` interface scans both verified complete replacement Parquet files under explicit row/byte ceilings, preserving duplicate multiplicity in order-independent monthly logical hashes. Revision IDs bind dataset and whole-file content. Logical columns must cover the full declared input schema. Four-dimensional scope cannot change. Reference, adapter, policy, configuration, transform, runtime and dependency lock identities are resolved explicitly.

The dependency DAG propagates historical month, reference and semantic changes to windows, temporal context, evidence and trained models. Reuse requires an exact new dependency fingerprint and readable hash-verified artifact. Uncached outputs remain scheduled for private rebuilding even when not logically invalidated. Candidate ID differences are a preview supplied from pinned analyses; the planner creates no ready snapshot or case mutation.

Acceptance D02/R02/P02: a complete fictional 12-month replacement changes February only; both January–September and February–October windows and its trained model invalidate. A reference-only change invalidates temporal context and dependent evidence. Reordered bytes preserve monthly logical content. Removing February preserves absence and invalidates both windows without zero filling. The old snapshot is retained and publication remains private.

Tests: initial import RED then 10 behavioral RED failures; final 11 passed, branch-aware coverage 94.20%. Predecessor durable job baseline: 39 passed. The complete-scan boundary is 100 MiB / at most one million rows; full-source qualification remains iteration 15.

## Rulings I made

1. Reuse the clean dedicated checkout, branching from updated main after PR #67 merged. Cost: concurrent branch work needs another checkout.
2. The planner emits a private rebuild/reuse preview; existing analytical builders and verified publication execute it. Cost: callers must run the scheduled assets before supplying a completion manifest; planning alone never claims a rebuilt result.
