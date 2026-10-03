# Epic 11 implementation evidence

Branch: `feat/epic11`, based on `main` at `071a4eafd6befd4479fb19f0725d6e97ed45013f`. Delivery: [PR #65](https://github.com/tauliang/fiscal-sentry/pull/65). Story 11.1 commit: `fd6e38a`; Story 11.2 commit: `c834367`; verified review fixes: `cb482b5`.

## Story 11.1 / #32

The React workspace consumes authenticated v1 responses with runtime validation. Snapshot discovery is scoped by verified identity; source dates, program, role, coverage, evaluation denominators and rule configuration stay visible. Missing checks/counts and failed or blocked analysis remain named unavailable states. Filters reset signed pagination, and late responses cannot replace a newly selected snapshot.

The signal screen displays six baseline and three scoring values with exact median/ratios, pinned revisions, evidence limits and role-aware provider history. Verified Parquet previews show original/normalized values, locators and flags. Raw preview values are textual, preserving nonfinite amount diagnostics and avoiding JavaScript rounding. Explicit contributing-row and co-occurrence requests retain their idempotency identity after a lost acknowledgment; bounded results disclose partial/truncated states and hidden edges.

Acceptance Q01/R02/A02 UI: synthetic HCPCS/Medicaid/billing/fictional version-1 fixtures contain baseline 20/22/24/26/28/30 and scoring 101/120/150, exact ratio 101/25, and a missing February history observation. Tests observed blocked analysis without an empty-result claim, unavailable February without zero-fill, pagination reset, wrong-snapshot rejection, verified source dates and original/normalized source rows. Real API fixtures reject unauthorized previews and limits over 1000 and return a two-row truncated preview pinned to the source snapshot.

Vitest: 42 passed; statements 99.58%, branches 96.18%, functions 98.78%, lines 100%, per-module 80% gate. TypeScript and Vite production build passed. Python: 592 passed, branch-aware coverage 91.95%; the upstream Starlette/httpx deprecation remains informational.

## Story 11.2 / #33

Case creation attaches an actual signal ID, uses a stable principal-scoped idempotency key on retry and focuses the case heading. The case workspace displays its own snapshots/bundles/version, all ten typed commands, separated factual/interpretive/request drafts, corrections and bounded immutable audit pages. Notes and tokens remain in memory; switching global snapshots or primary views preserves an open case. Sign-out/session expiry clears the workspace and fences late creation responses.

A 412 preserves the draft, exposes the exact conflict message and requires loading the latest version followed by explicit reapplication with a new command ID. Lost acknowledgments retry the original command body/ID. Continued editing during an uncertain save stays unsaved when the original acknowledgment arrives. Verified role/assignment controls expose distinct-reviewer approval; material edits invalidate approved readiness. Server checks remain authoritative.

Exports pin the current version, disclose later edits and keep downloads unavailable until completion. Download retrieval is authenticated, bounded to the declared size (maximum 100 MiB), SHA-256 verified and released through a temporary blob URL that is revoked immediately. Failed packaging and unavailable evidence are visible; no public link, saved draft or external referral is created.

Acceptance C01/C03/C04 UI: Playwright builds actual HCPCS/Medicaid/billing/fictional publications, PostgreSQL catalog/case records, signed OIDC identities, bounded query outputs and immutable exports. Five Chromium tests cover source preview → exact signal → pinned case → disposition → verified download; competing assigned-analyst session preserves `unsaved explanation`, explicit reapply records the new version, activated clean snapshot does not replace old case evidence, and reopening/adding evidence after export acceptance leaves the package's earlier closed disposition unchanged. A distinct fictional reviewer approves a frozen basis; the assigned analyst's next material note returns the case to review. Creation/command acknowledgments are deliberately dropped after real backend commits; retries produce one creation and one note event, with later draft edits retained. Tampered lineage produces failed packaging/no download and an evidence integrity alert; restoring it permits explicit evidence reload. Both query templates return real scoped results and limits. No local/session storage entries exist.

Vitest: 53 passed, statements 97.95%, branches 94.35%, functions 98.62%, lines 100%; every production module meets the 80% gate. TypeScript/Vite production build passed. Affected Python API/case/job regressions: 119 passed. Full Python baseline plus additive Story 11.1 routes: 592 passed at 91.95% branch-aware coverage. Chromium: five passed. Visual inspection of the complete case screen confirmed visible scope/version, readable tables, labeled draft controls and a packaging failure alert.

CI includes locked Python/Node installation, per-module browser coverage, build and real PostgreSQL/Chromium acceptance. GitHub run 37129698193 had zero executed steps: the job did not start because account payments failed or the spending limit needed increasing. Hosted qualification remains blocked until the account issue is resolved; local tests passed.

## Rulings I made

1. Reuse the clean dedicated checkout on the requested branch from updated main. Cost: concurrent local branch work needs another checkout.
2. Qualify the pinned browser stack on bundled Node 24.19.0 because Node 25 is outside the test tools' engine range. Cost: development and CI need a compatible documented LTS runtime.
3. Add scoped snapshot discovery and verified-session endpoints because the previous API had neither. Cost: additive API contracts require regression coverage.
4. Display related-case counts and unqualified reference timelines as not evaluated until the service supplies those observations. Cost: those discovery conveniences remain unavailable; the UI does not invent a count or reconciliation result.

5. Simulate the competing review through a second session of the assigned analyst, because case edits require assignment. Cost: browser acceptance does not pretend that an unassigned second identity has edit authority; distinct reviewer authorization remains separately exercised.

## Final branch review and fix verification

A fresh `gpt-6-astra` reviewer inspected the complete branch read-only and found two Important failures, with no Critical or deferred Minor findings. The session-expiry handler now clears in-flight creation state, so reauthentication can create a case. A new bounded query clears the previous job; the accepted job owns its template, so a lost acknowledgment cannot refresh or reinterpret an older job's rows under another template. Both template-switch directions have regressions.

The three new assertions failed against the original implementation, then passed after the fixes. Final Vitest: 56 passed; statements 97.96%, branches 94.78%, functions 98.62%, lines 100%, every module above 80%. TypeScript/Vite build passed. Full Python: 592 passed at 91.95% branch-aware coverage. All five real Chromium/API/PostgreSQL acceptance flows were rerun after the fixes.

The reviewer explicitly set aside the following; the executor retained each as a ruling, in this order:

6. Live source qualification and production OIDC/worker deployment remain outside the synthetic milestone. Cost: real-source scale and deployed identity/workers remain unqualified.
7. Hosted CI cannot be established from local success while account billing blocks execution. Cost: remote qualification remains unknown until the account issue is resolved.
8. Related-case counts and qualified enrollment/action timelines retain the earlier unavailable-state ruling. Cost: those discovery conveniences remain unavailable until upstream observations exist.
9. Complete archive discovery beyond 100 snapshots retains the documented bounded pilot contract. Cost: older releases outside that list need a future archive browser.
10. Richer run management, advanced queue filters and graphical provider visualization remain beyond the two stories' concrete scope. Cost: those broader design conveniences remain future work; scoped tables and durable read views are implemented.
11. Lockfile transitive internals use pinned dependencies and compatible-runtime/test qualification without third-party source audit. Cost: dependency implementations are not independently audited.

No minor findings were deferred. No live deployment or full-source qualification is claimed.
