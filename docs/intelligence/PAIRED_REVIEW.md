# Checking reporting changes and services across codes

Use `paired_review.review(codes, records, classification)` inside the protected workspace after checking the assignment, review boundaries, receipt history and source scope. Supply two distinct linked codes, all received reference editions in receipt order, and the case classification. Each [operator-approved reference](../deep-dive/REGISTRY.md) must belong to that case. Without paired evidence the result carries no payer, no inferred mapping result and no amount.

## Operator contract

Submit one consolidated review per edition using an audit reference for the volume question. Set `payload.paired_review.contract_version` to 2 and include the classification, source version (for example `v1`), the two codes, the cutoff day in `as_of` and the first growth month in `onset`. Use UTC dates. Supply three arrays, empty for unavailable evidence. Keep all aliases and line-level inputs in protected storage.

* **Handoffs.** Each entry identifies the program, payer, month and code. Supply dated submission, conversion, publication and optional mapping replay under `stages`, following the [aligned population format](../deep-dive/HANDOFFS.md). Reuse the population key only for the same verified lines. A missing stage, changed population, withheld lines or unavailable processing date blocks attribution for that path. The first change is the earliest documented loss among comparable paths. The recovery check compares consecutive published months in one payer and program. Restored counts cover the three months starting at onset and require an aligned replay for every contributing payer in those months.
* **Policies.** Provide the payer, program, service month, code, dated rule version, inclusive start and exclusive end. Mark completeness, approved linkage and authorization coverage separately. Identify incomplete payer feeds even when they returned no decisions. A missing rule or linkage suppresses the affected comparison, covered units and dollar totals. Provide the old and new policy when a line changes codes.
* **Lines.** Follow the [protected ledger](../deep-dive/PAYMENTS.md) with a code on every event. Supply the current code on each root. A code change requires a correction or replacement. Each paid root contributes its final covered balance once, regardless of earlier codes. Only enter a verified expansion or line-split reference after confirming that dated records support the particular lines. Compare duplicate candidates within a program, payer, code, patient, service date, clinician, modifier set and units. Distinct verified encounters and documented splits on the same claim are separate from possible repeat payments. Shared service dates across codes alone never count as duplicates.

Retain the underlying evidence, edition digests and date-stamped receipts in the registry. Send later corrections as new editions of the same finding with `supersedes`. The projection lists source versions and dates and shows only aggregate results from the current edition. These observations apply to supplied records. Even an explained mapping loss cannot settle a question about treatment, and a matching pair of paid roots still requires review.

## Two isolated exercises

Use [paired_reference](../../tests/integration/deep_fixtures/paired.py) on separate synthetic case UUIDs in the disposable test server. Register and receive the supported edition through the synthetic operator catalog. Keep historical approvals independent.

1. In the **mapping** exercise, the conversion log shows a loss in December and the August publication shows partial recovery against July. A simulated correction restores 2,439 and 2,876 identifiers across the two codes for December through February with no change in line counts. Neither code has a supported volume explanation.
2. In **discrepancy**, one simulated 97530 root changes to 97110 on replacement. Two distinct paid 97110 roots now match on the same encounter. A separate 97530 line from the same date stays outside that potential duplicate group. Check the claim and payer documentation before any conclusion.

Run the [paired review tests](../../tests/unit/deep_dive/test_paired_review.py) alongside the original handoff, payment and volume tests. A missing historical audit keeps the two questions unresolved regardless of either simulation.
