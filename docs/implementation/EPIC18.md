# Epic 18 implementation evidence

Base `7991a9118dfd8b114d1839878a20498e310d3083` from updated `origin/main`, including merged PR #71. Branch `feat/epic18`; parent #52, stories #53 and #54.

Story 18.1 Q03 linkage extension: fictional three-record fixture with two usable matching NPIs and one missing identifier produces one exact dated identifier group, null probabilistic candidates and no invented NPIs. Raw whitespace remains in source diagnostics; normalized grouping never confirms registry resolution. Shared-address records with different usable NPIs remain distinct with contradiction context. A name change retains separate January/February observations. Configuration changes alter resolution identity; record-order changes do not.

Focused verification: 17 tests passed, 94.85% combined linkage module coverage. Tests first failed against the absent behavior, then passed against the implementation. Probabilistic linkage and live candidate generation remain deferred under the approved conditional execution contract. No reviewed enrichment or linkage policy exists, so Splink is not installed or activated.

Story 18.1 full milestone: 805 tests passed, 91.82% branch-inclusive coverage. Inherited baseline: 788 tests passed. Raw sources remain on configurable disk paths and no raw data was added to Git.

Story 18.2 D02/E01/P02 extension: a registered version-1 fictional proposal pins two dated observations (one missing NPI), policy/configuration and dependency base fingerprints. A scoped reviewer acceptance creates identity view 1, an append-only decision and a private invalidation plan. Reference-dependent assets and descendants require rebuild; source-only assets remain unchanged. Case bundle and signal hashes remain unchanged, as do raw NPIs. Repeated commands return the same receipt; changed bodies, stale versions and hash mismatches conflict. Concurrent reviewers produce one winner. Missing evidence and an injected database failure after event writes roll back the entire transaction. Contradictory valid NPIs cannot be accepted. A new configuration produces a distinct pinned proposal and view version.

Focused verification: 43 tests passed, 92.40% combined linkage/API/invalidation coverage. New behavior was exercised against failing scaffolds before implementation; initial API fixture errors from an incomplete dbt PATH were corrected before green verification. Regression tests reproduced mismatched view-head hashes and source/configuration cache reuse before the constraints and fingerprints were corrected. Web: 77 tests passed, 96.91% statement coverage and 93.66% branch coverage; LinkReview has 92.72% statement coverage. Eight real browser/API/PostgreSQL tests passed, and the production web build passed. The existing case-focus test now awaits its asynchronous focus effect.

Story 18.2 full milestone: 820 tests passed, 91.76% branch-inclusive Python coverage. Git diff whitespace checks passed and no raw tabular artifacts are tracked. GitHub run 37152140044 at Story 18.1 commit e09d0c2 executed no steps: account payments/spending-limit settings prevented the job from starting. Local verification remains the available evidence.

Final independent review identified one Important retry issue: reopening or primary navigation could discard an uncertain command. Three regressions failed first, then passed: lost-acknowledgment reopening protection, retained commands across primary navigation, and recovery after a definitive stale-version rejection. The UI now preserves the active session review and disables proposal reopening until uncertain commands are reconciled. No additional actionable findings or deferred minors were reported.

Rulings made during implementation and review (in decision order):

- Reuse the clean dedicated checkout on the requested feature branch — established workflow and no concurrent edits — cost if wrong: relocate work to a separate checkout.
- Implement the conditional blocked probabilistic path and defer Splink/candidate generation — verified dated enrichment with independent attributes and reviewed linkage policy are unavailable — cost if wrong: qualify enrichment and add the gated engine later.
- Define strict dated observation/evidence contracts and bounded exact-NPI grouping — the plan leaves concrete linkage wire shapes unspecified — cost if wrong: version and adapt the schemas.
- Register only operator-supplied fictional uncertain-link proposals for review — live enrichment and probabilistic generation remain blocked — cost if wrong: add a qualified proposal producer later.
- Define scoped immutable proposals, append-only decisions and versioned identity views — concrete review wire/database shapes are unspecified — cost if wrong: version and migrate those contracts.
- Extend iteration 14's bounded dependency DAG with identity-view reference fingerprints — link changes are not source-Parquet replacements, and must not rewrite old publications — cost if wrong: adapt the planner to a qualified future consumer.
- Live enrichment, Splink and automatic candidate generation remain deferred — the approved conditional boundary visibly blocks unavailable prerequisites — cost if wrong: qualify enrichment/policy and add a gated producer.
- Fictional enrichment and operator-supplied policy/base fingerprints remain trusted fixture inputs — scoped administrators register evidence-backed fixtures, and live registration is blocked — cost if wrong: qualify authorities and fingerprint producers before live use.
- Analytical rebuild/publication remains separate from durable private invalidation plans — the existing qualified publication gate protects historical evidence — cost if wrong: connect a future qualified analytical consumer.
- Identity views record observation pairs without transitive clustering — the version-1 interface reviews individual pairs and never infers missing identifiers — cost if wrong: design and qualify a separate cluster contract.

Final verification after the review fix: 820 Python tests passed, 91.76% branch-inclusive coverage; 80 web tests passed, 96.79% statement and 93.56% branch coverage (LinkReview: 92.06% statement, 85.50% branch); eight browser tests passed; production build and whitespace checks passed. Story commits e09d0c2 and 8285249 were individually pushed. GitHub run 37152850764 at 8285249 also executed no steps because account billing/spending-limit settings prevented startup.

Pull request: [#72](https://github.com/tauliang/fiscal-sentry/pull/72), targeting main from feat/epic18. Review fix commit: 459994a.
