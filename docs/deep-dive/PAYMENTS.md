# Reconciling 97530 claims

Run `payments.reconcile(batch)` only inside the approved environment on the
registered, case-scoped claims payload. The outer service checks identity, scope,
receipt, version, access and correction history. Never send the input, internal
`Decision` objects or validation exceptions from the model to a client. A compact
synthetic example is in [payments.py](../../tests/integration/deep_fixtures/payments.py).

## Version 1 contract

* The batch identifies one biller and USD ledger, source record, version, cutoff,
  nine published monthly totals (null for unknown), payer-month coverage and lines.
  Declare each contributing program and payer, including incomplete feeds. Each
  month carries its applicable payment policy version or null.
* Use opaque, stable, case-specific `ln_` aliases followed by 12–64 lowercase
  hexadecimal characters. Preserve the original program, payer, claim and line
  root across corrections. The protected adapter normalizes service fields to the
  current edition, with prior versions retained under the external reference.
  It supplies patient and clinician linkage keys, servicing role, service date,
  97530 modifiers, submitted units, encounter linkage if verified, release
  disposition and any unresolved cross-payer linkage group.
* A line starts with a zero submitted event. Each numbered decision links to its
  predecessor. Use ascending payer sequence and nondecreasing decision dates.
  Event IDs are local to the line root. Paid, corrected and replacement amounts
  are total balances in integer cents. A reversal reports the positive amount
  taken back. Covered units are the remaining covered quantity after the event.
  A void cancels the remaining balance. Denials and voids carry zero balances.
  Each corrected or replaced submission counts once toward submitted lines.
* An incompatible batch fails with a schema, date or scope error. Identical
  feeds and events collapse. Broken histories and disputed versions remain
  visible as unresolved. Missing originals are unmatched. A shared key across
  programs alone does not link a claim.

## Reading a result

The published gap equals published lines minus included roots. Filtered,
withheld and unlinked roots remain visible alongside the payer decisions.
A gap can persist after accounting for release filters. Keep it open for review.
Distinct claims use scoped roots. Service dates and covered units count final
paid lines. Counts describe observed records. Check completeness before comparing
them. Missing policy or incomplete records suppress dollars. An unresolved or
unmatched chain also suppresses the affected aggregate. Final reversed line
counts exclude later replacements. Reversed cents include full, partial and
implicit offsets. Per-line negative adjustments are already included in net paid.
Net paid measures payer decisions and cannot establish loss.

A new source version or correction creates a new reconciliation ID. The case
service must retain the earlier result and require renewed review of dependent
work. The simulation in [the tests](../../tests/unit/deep_dive/test_payments.py)
covers replay, overlapping keys, conflicting evidence and late corrections.
