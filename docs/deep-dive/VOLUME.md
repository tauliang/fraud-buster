# Testing growth against the paid ledger

Use `volume.analyze(batch, evidence)` inside the approved payer environment.
The [illustrative growth records](../../tests/integration/deep_fixtures/volume.py)
must identify the same claims version as the registered [ledger](PAYMENTS.md).
Each dated observation cites an approved item in the protected source, records
support, contradiction, an observed absence of change or unavailability, and can
link verified expansion to specific paid lines. Unavailable staffing evidence
leaves hiring unknown. An absent observation is also unavailable.

The report shows each month separately against the median of the six baseline
months. It counts unique protected recipients only with suitable linkage, and
states the denominator for known rendering clinicians. A missing month or an
unresolved payer chain prevents a complete unit comparison. Compare contributing
payers before drawing conclusions. Public data alone yield no service estimates.

* Standardized lines count distinct verified encounters within recipient, date,
  code, modifier set, rendering clinician and role. Lines without an encounter
  key remain separate. The modifier check compares the observed combinations
  against the baseline set. A supported split requires more paid lines with
  unchanged units, standardized counts, service-date counts and recipients,
  dated reporting evidence and no flagged payments.
* Residual units are the positive increase over the baseline median after
  subtracting independently linked additional units. Multiple expansion records
  covering the same line count once. Conflicted factors and duplicate candidates
  receive no credit. This is a comparison for review, never a finding that
  care occurred or an estimate of improper payment.
* The duplicate screen checks independent paid roots with matching protected
  recipient, date, code, modifiers, clinician, role and billed units. It separates
  prior unsuccessful submissions, replacements, distinct verified encounters
  and corroborated same-claim splits. A candidate requires manual review of
  encounter times, billing rules and later reversals. Missing clinicians limit
  the screen. Local linkage cannot rule out cross-payer duplicates.

[Tests](../../tests/unit/deep_dive/test_volume.py) exercise each interpretation
on separate simulations. None of these records explains the historical lead.
