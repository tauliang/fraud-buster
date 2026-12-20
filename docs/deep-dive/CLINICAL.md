# Sampling and clinical review

Freeze the output of `clinical.sample(claims, growth, plan)` before accessing
treatment evidence. The version 1 [simulation](../../tests/integration/deep_fixtures/clinical.py)
uses fictional rules. No time or unit conversion is available from public counts.

## Drawing the sample

Use all observed final paid roots. A stratum is one service month. Each of six
baseline and three surge strata retains the eligible denominator, requested size,
actual draw, shortfall and completeness. Incomplete strata limit the population
to the observed records. Within each month rank the opaque keys by a canonical
digest of the seed, month and key, then take the requested number without
replacement. A shortage stays in that month. Target all suspected independent
duplicate roots and all lines meeting the predeclared billed-unit threshold.
A selected key can appear in both groups and have both targeting reasons.

The frozen record identifies its source versions, reconciliation, eligible-key
set, inclusion rule, sampling date, seed, sizes and selections. It contains no
clinical outcomes. Keep that record and its registered sources under case access
controls. A later source revision requires a new review.

## Checking an examined line

An authorized reviewer works with the protected records. The registered note
edition maps selected aliases to coded observations, each with source citations.
Resolve these opaque citations within that exact approved edition. Reviewers
need current permission for the same case and evidence. Never put note text,
names, local paths, date-level records or raw minutes into the case report.

`clinical.assess(claims, frozen, record)` checks treatment and independent
encounter evidence, clinician, corrected dates, coverage, overlap and claim
history. A missing note remains unverified. Contradictions and supporting
citations stay together. The effective program and payer rule must specify the
minimum minutes for each allowed unit, modifier requirements, individual service
and authorization conditions. A missing rule leaves units unverified. An
allowable dollar amount requires an explicit payer determination under that
rule and an available payment balance. Independent monetary review remains
separate.

`clinical.summarize(frozen, outcomes)` reports pending, examined, supported,
unsupported, disputed and missing records separately for random and targeted
work. The unique total counts each examined line once. Limit any conclusion to
those lines. See [clinical tests](../../tests/unit/deep_dive/test_clinical.py)
for examples of unresolved conflicts and replay.
