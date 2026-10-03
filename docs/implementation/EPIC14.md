# Epic 14 verification

`feat/epic14` starts from merged main `16d2054` (Epic 13 PR #67).

## Story 14.1 / #41

The strict `plan_backfill` interface scans both verified complete replacement Parquet files under explicit row/byte ceilings, preserving duplicate multiplicity in order-independent monthly logical hashes. Revision IDs bind dataset and whole-file content. Logical columns must cover the full declared input schema. Four-dimensional scope cannot change. Reference, adapter, policy, configuration, transform, runtime and dependency lock identities are resolved explicitly.

The dependency DAG propagates historical month, reference and semantic changes to windows, temporal context, evidence and trained models. Reuse requires an exact new dependency fingerprint and readable hash-verified artifact. Uncached outputs remain scheduled for private rebuilding even when not logically invalidated. Candidate ID differences are a preview supplied from pinned analyses; the planner creates no ready snapshot or case mutation.

Acceptance D02/R02/P02: a complete fictional 12-month replacement changes February only; both January–September and February–October windows and its trained model invalidate. A reference-only change invalidates temporal context and dependent evidence. Reordered bytes preserve monthly logical content. Removing February preserves absence and invalidates both windows without zero filling. The old snapshot is retained and publication remains private.

Tests: initial import RED then 10 behavioral RED failures; final 11 passed, branch-aware coverage 94.20%. Predecessor durable job baseline: 39 passed. The complete-scan boundary is 100 MiB / at most one million rows; full-source qualification remains iteration 15.

## Story 14.2 / #42

Migration 008 adds durable recovery attempts, staging inventory and explicit retention holds. Recovery claims/heartbeats and Dagster observations bind accepted request inputs, deterministic executor identity, generation and owner token. Expiry does not authorize a concurrent writer. Successful outputs match accepted revision/reference/scope/rule inputs before the existing verified publisher runs without activation. Nested publication/request updates are atomic. Cancellation waits for the executor; terminal publication stays immutable.

Staging collection requires an exact cataloged object owned by a failed/cancelled pipeline, a seven-day default grace period, unchanged bytes and no catalog reference or administrative hold. Completed objects are retained. Deletion repeats checks under nonblocking catalog locks and uses descriptor-relative no-follow file operations. It accepts only direct staging children. Filesystem unlink does not roll back with a catalog transaction; a crash can leave a stale inventory row but cannot remove a published object under this policy.

Acceptance P01/P02/P03/O01 retention: lost acknowledgement reattaches the same execution; repeat publication leaves one ready snapshot. An expired missing executor permits attempt 2, and attempt 1 is fenced. Real Dagster observation verifies the run key/input tags. A complete orphan is independently replayed and published inactive while the prior channel and a pinned historical case remain unchanged. Incomplete completion fails explicitly; corrupted analytical evidence cannot update the request. Cancellation before publication succeeds only after executor termination, and cancellation after commit preserves publication. Staging holds and nested historical references added after candidate selection prevent deletion; fresh and changed scratch are retained.

Tests: corrected the analysis fixture to its required administrator role, then observed seven behavioral RED failures against the empty recovery interface. Missing heartbeat/observation interface observed RED before implementation. Focused final: **12 passed**, branch-aware coverage **90.23%** (recovery 89%, retention 92%). Milestone checks before review: Python **659 passed**, branch-aware coverage **92.14%**; frontend **67 passed**, all per-file 80% gates; TypeScript/Vite build passed (existing large-chunk advisory); Playwright **7 passed** in 13.3 seconds. Locked Python dependencies: 111 compatible packages.

## Rulings I made

1. Reuse the clean dedicated checkout, branching from updated main after PR #67 merged. Cost: concurrent branch work needs another checkout.
2. The planner emits a private rebuild/reuse preview; existing analytical builders and verified publication execute it. Cost: callers must run the scheduled assets before supplying a completion manifest; planning alone never claims a rebuilt result.

3. Recovery addresses accepted request UUIDs while completion manifests retain publication UUIDs. Cost: operator tooling must distinguish request, execution and publication IDs.
4. Collection deletes only failed/cancelled staging and retains all completed objects. Cost: completed orphan storage grows until an explicit retirement policy is implemented.
