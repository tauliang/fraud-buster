# Independent checks for examined 97530 lines

A case assignee selects one examined line and names two reviewer accounts and a
separate adjudicator. The application resolves all three against the existing
[verified person authority](../design/INDEPENDENT_REVIEW_AUTHORITY.md). It rejects
aliases of the same person. Each participant must have the reviewer role and
current access to the case and evidence. The simulated accounts in the tests
demonstrate the protocol. They do not establish independent real-world review.

## First passes and disagreements

The case stores a frozen source digest, approved editions, claim reconciliation,
sample and clinical assessment IDs, effective rule, line measures and protected
citations. The authority fingerprint covers the entire identity binding. Keep
the underlying state protected. Use `reviews.project` for reads and exports.

Each assigned person sees neutral figures and citations to check inside the
approved source. The reviewer records a finding, active seconds, rationale,
cited records and an explicit payment check. The first pass omits targeting
reasons, automated conclusions and all pending opinions, including the author's.
The same restriction applies when the person uses another account. The second
submission discloses both originals together and starts the follow-up clock.

A disagreement remains open until the designated third person records a
resolution. Unresolved adjudications and both first opinions stay in history.
A changed source or person binding removes current verification. Corrected
evidence retires affected rounds and retains earlier snapshots.

## Restart a stale line review

If an identity binding changes and the evidence is unchanged, the current
assignee can open **97530 investigation steps** → **Line review** and locate
the stale line. Verify the two reviewers and adjudicator, enter their accounts
and choose **Restart independent review**. This action is unavailable to a
blinded reviewer, including an assignee taking a first pass. If necessary,
reassign the case to an authorized person outside the blinded pair.

The replacement stays on the same line and needs two new opinions. The earlier
round remains in history. An undisclosed opinion stays private. Service decisions are stored at the episode level. Restarting a disclosed
round reopens any supported-service or billing-error finding for volume,
even if another line may have supported it. Reassess that question after
the new opinions are resolved. The identifier decision stays in place. For changed evidence, link the corrected edition and
recheck the affected line before assigning a new review.

## Reading verified differences

The signed difference is final net paid minus the payer's allowable amount.
Reversals and other adjustments are already in final net paid. Verification
requires a current, resolved finding and two independent checks citing the
payer determination. A third person can provide the second check during
adjudication. One check alone cannot establish a difference. A missing
determination is distinct from a zero amount. The summary separates negative
differences, positive differences, disputed, pending, missing and superseded
items. No reviewed amount estimates population loss.

## Decisions and urgent handoffs

Record each question separately with current support and contrary findings.
A supported service or billing error requires a matching resolved line review.
For a conduct concern, cite independent dated evidence of an alteration or
repetition after a warning. A missing ID, unsupported line or payment difference
alone cannot establish intent. Decisions do not automatically close the case.

The verified assignee may draft an urgent handoff while reviews remain open.
Record scope, urgency and unresolved items, leaving figures to the verified
summary. This step sends nothing and initiates no referral or payment action.
The [domain tests](../../tests/unit/deep_dive/test_reviews.py) cover identity
changes, unresolved amounts and late corrections. The original review studies
and their scoring remain separate.
