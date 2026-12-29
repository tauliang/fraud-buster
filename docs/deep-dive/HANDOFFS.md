# Locate a gap in servicing IDs

Start with the unsent [identifiers request](REGISTRY.md). Ask for contributing programs, submission versions and layouts, conversion logs, validation errors, rejected records, correction history and publication filters. June 2022 through February 2023 are **service months**. They cannot establish processing dates, a payer or a state. Without an approved source, stop at the draft.

## Read the trace

The operator aligns the same lines across stages in the protected system. The investigator selects a service month and inspects each payer and program separately. The trace shows the processing date for each stage, when known.

| Observation | What the trace supports |
| --- | --- |
| IDs already absent or invalid at submission | The submitted data already had a gap. Its origin before submission is unknown. |
| Fewer usable IDs at conversion or publication | Inspect the adjacent records. Both must describe the same aligned line population. |
| Missing log, changed population, unmatched or withheld lines | Do not attribute a loss across that boundary. A missing stage remains unknown. |
| Publication differs from HHS | Reconcile the signed difference, computed as observed publication minus HHS, before interpreting the increase. |

The first gap is the earliest documented one by service month and then reporting step. The protected result retains the adjacent references. A fall in the usable count measures the **net** change for the aligned population. Coverage counts usable IDs per observed line. Observed lines partition into usable, missing and invalid IDs. Unmatched and withheld lines are separate. Monthly totals remain unknown when any contributing publication is absent.

The comparison counts other distinct billers on the same program, payer and reporting system. Eligible billers have positive observed lines in all nine months. A match means full coverage in all six baseline months and zero coverage in all three later months. Incomplete histories and excluded billers sit outside the denominator. An empty denominator is a limitation. A shared pattern alone cannot establish the cause.

## Reproduce a synthetic replay

Use [the fictional handoff fixture](../../tests/integration/deep_fixtures/handoffs.py) in an isolated synthetic case. The version 1 payload carries the classification, source handle and version, original mapping version, protected target alias, contributors and peer histories. Each contributor names the program, payer and system. Each service month may have submission, conversion, publication and replay records. Each record supplies a protected population alias, a source handle, processing date or null, and the six counts above. No patient or clinician identifiers belong in the payload.

1. Approve `handoff_payload()` as source `handoff`, version `v1`, question `identifiers`. For December, compare 569 usable IDs at submission with zero after conversion.
2. Approve `handoff_payload(corrected=True)` as version `v2`, superseding `v1`. The new mapping needs distinct supporting records for the identical population. The replay preserves the original counts. A changed original requires separate source review.
3. Confirm that the three-month coverage rises from 0/2,439 to 2,439/2,439, with zero change in line count. The monthly mean remains 813 lines, 734.5 above the six-month median of 78.5. This simulation leaves the billing question open. It establishes nothing about actual payer submissions or treatment.

## Verify

```sh
.venv/bin/python -m pytest -q tests/unit/deep_dive/test_handoffs.py \
  --cov=fraud_buster.deep_dive.handoffs --cov-branch --cov-fail-under=80
(cd web && npm run coverage -- src/features/deepDive/Handoffs.test.tsx \
  --coverage.include=src/features/deepDive/Handoffs.tsx)
```
