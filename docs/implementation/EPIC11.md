# Epic 11 implementation evidence

Branch: `feat/epic11`, based on `main` at `071a4eafd6befd4479fb19f0725d6e97ed45013f`.

## Story 11.1 / #32

The React workspace consumes authenticated v1 responses with runtime validation. Snapshot discovery is scoped by verified identity; source dates, program, role, coverage, evaluation denominators and rule configuration stay visible. Missing checks/counts and failed or blocked analysis remain named unavailable states. Filters reset signed pagination, and late responses cannot replace a newly selected snapshot.

The signal screen displays six baseline and three scoring values with exact median/ratios, pinned revisions, evidence limits and role-aware provider history. Verified Parquet previews show original/normalized values, locators and flags. Raw preview values are textual, preserving nonfinite amount diagnostics and avoiding JavaScript rounding. Explicit contributing-row and co-occurrence requests retain their idempotency identity after a lost acknowledgment; bounded results disclose partial/truncated states and hidden edges.

Acceptance Q01/R02/A02 UI: synthetic HCPCS/Medicaid/billing/fictional version-1 fixtures contain baseline 20/22/24/26/28/30 and scoring 101/120/150, exact ratio 101/25, and a missing February history observation. Tests observed blocked analysis without an empty-result claim, unavailable February without zero-fill, pagination reset, wrong-snapshot rejection, verified source dates and original/normalized source rows. Real API fixtures reject unauthorized previews and limits over 1000 and return a two-row truncated preview pinned to the source snapshot.

Vitest: 42 passed; statements 99.58%, branches 96.18%, functions 98.78%, lines 100%, per-module 80% gate. TypeScript and Vite production build passed. Python: 592 passed, branch-aware coverage 91.95%; the upstream Starlette/httpx deprecation remains informational.

## Rulings I made

1. Reuse the clean dedicated checkout on the requested branch from updated main. Cost: concurrent local branch work needs another checkout.
2. Qualify the pinned browser stack on bundled Node 24.19.0 because Node 25 is outside the test tools' engine range. Cost: development and CI need a compatible documented LTS runtime.
3. Add scoped snapshot discovery and verified-session endpoints because the previous API had neither. Cost: additive API contracts require regression coverage.
4. Display related-case counts and unqualified reference timelines as not evaluated until the service supplies those observations. Cost: those discovery conveniences remain unavailable; the UI does not invent a count or reconciliation result.
