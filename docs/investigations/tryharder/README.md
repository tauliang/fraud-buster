# Real-data investigation record

The investigation uses the downloaded HHS public Medicaid HCPCS aggregate, with the other pinned HHS source files verified for identity, schema, row count and bytes. Models use count/coverage features. Monetary amounts are excluded because the available HCPCS amount field is not qualified for this analysis. An original cell's beneficiary count is not summed into a unique-patient denominator.

## Verified population

| Measure | Actual result |
| --- | ---: |
| HCPCS input rows | 238,015,729 |
| Selected rows | 229,765,307 |
| Unusable billing identity | 7,875,538 |
| Unsupported code | 374,884 |
| Complete partitions | 256 / 256 |
| Qualification elapsed seconds | 837.58 |
| Qualification peak RSS bytes | 4,584,046,592 |

HCPCS source SHA-256: `f646d426126638dd0177cb14a86bfe7d7e9ed6b081a3e1c270bfe5070fb3fb94`. All source rows reconcile to selected rows plus disjoint primary exclusions. Original publisher row groups and row positions remain in the external typed partitions. The measured qualification code commit was `411fb3b6d70943759cb4d0158f9a92eb9a5bbfb6`.

The official OIG current exclusion snapshot was downloaded and pinned: 10,802,977 bytes, SHA-256 `7483d47bc48734f7955095d51d13dd1111b11cc8a60f54ebe894806e6c293c03`. It contained 84,093 records, of which 75,170 lacked a usable structural NPI for exact matching. This snapshot is current-context evidence with incomplete reinstatement/waiver/history coverage; it does not prove a historical payment violation. [Official OIG source](https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv).

## Qualification limits and findings

The first monolithic full-population feature attempt failed at the 2 GiB DuckDB memory limit in approximately 30 seconds. It produced a failed manifest and no publishable finding. The replacement partitions feature work by service-family hash while preserving complete provider histories. Its full-population run completed in 705.92 seconds with 5,014,454,272 peak RSS bytes, pinned to code commit `69ec667aa86e16a1ea9e7f0abf6cd060eb029f5d` and feature manifest `6c2858b917b12225b883788850a79ccb2b0df464a87991c4cedb0607f0cf1393`.

It produced 129,684,323 billing-provider/code/month observations: 64,789,565 had enough history for scoring and 64,894,758 did not. The persistent-growth screen found 73,466 qualifying windows across 16,324 billing NPIs in 2018–2023, plus 7,378 preliminary-2024 windows across 2,714 billing NPIs. Providers can appear in both periods. These are count-based screening results, not fraud determinations or distinct cases. They do not establish illegality, a payment loss, or independent corroboration. The screen requires a six-month baseline and three months of sustained growth; its exact integer threshold is defined in `hypotheses.py`.

The completed features are retained outside Git. Downstream corrections use verified ancestry adoption only when original predecessor identities, source bytes, reference payloads, policies and feature-producer code match. Models, evaluation and reviews have their own descendant manifests.

A subsequent operational validation under commit `8c1705c290d12706846be78dfdbcedd78afc9d41` verified unchanged feature-producer ancestry and completed scoring for 38 service-code cohorts (758,648 observations) before deliberate interruption. This is an incomplete, early-order operational check, not a representative evaluation or complete primary-population scoring run. Full scoring, similarity and relationship-community execution remain pending. This was not a measured resource-budget failure. Original qualification and full features are checkpointed; scoring resumes at stage granularity and will restart its computations. The partial validation inventory and artifacts are retained in external storage as `partial-model-validation.json` and are not accepted as a complete score-stage manifest.

No credible multi-provider fraud cluster or independently corroborated new fraud case has been established. The identification goal remains unmet. No provider accusation, model promotion, population precision/recall or financial recovery claim follows from these counts.

The remaining evidence needs are a qualified clinical service-family mapping; historical exclusion/reinstatement/waiver coverage; documented exact-NPI case identities and conduct intervals, including at least five observable held-out cases; and two distinct authenticated reviewers checking member-level evidence and plausible benign explanations. Missing evidence must remain unknown. The software can autonomously process and rank observations, but cannot fabricate those facts or reviewers.

The binding method is [the investigation design](../../design/TRYHARDER_INVESTIGATION.md), and operational instructions are in [the runbook](../../runbooks/tryharder-investigation.md). Per-story verification and limitations are recorded under `docs/implementation/TRYHARDER_01.md` through `TRYHARDER_12.md`. All original data, curated populations, fitted models and dossiers remain in configured external storage.
