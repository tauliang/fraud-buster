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

The [OIG exclusion snapshot](https://oig.hhs.gov/exclusions/downloadables/UPDATED.csv) is pinned at 10,802,977 bytes with SHA-256 `7483d47bc48734f7955095d51d13dd1111b11cc8a60f54ebe894806e6c293c03`. Of 84,093 records, 8,924 had a structurally valid NPI. Three of those records carried a waiver indicator.

## Replaying the OIG screen

Rebuild the references and candidates from the pinned CSV under a new protocol. Earlier runs interpreted the text `0` as a waiver and suppressed all exact matches. Preserve their manifests for comparison.

An empty, `0` or `00000000` waiver date clears the automated hold only if the waiver state is blank or the source omits the state column. A populated state, other date value, missing date column or truncated waiver field requires review. A hold does not establish that a waiver applies.

Check the billing and servicing NPIs separately and require the interval to cover the full service month. Count each original source row once when reporting volume across roles. Verify identity, historical coverage, reinstatement, waiver scope and payment records before drawing conclusions from the current snapshot.

## Qualification limits and findings

The first monolithic full-population feature attempt failed at the 2 GiB DuckDB memory limit in approximately 30 seconds. It produced a failed manifest and no publishable finding. The replacement partitions feature work by service-family hash while preserving complete provider histories. Its full-population run completed in 705.92 seconds with 5,014,454,272 peak RSS bytes, pinned to code commit `69ec667aa86e16a1ea9e7f0abf6cd060eb029f5d` and feature manifest `6c2858b917b12225b883788850a79ccb2b0df464a87991c4cedb0607f0cf1393`.

It produced 129,684,323 billing-provider/code/month observations: 64,789,565 had enough history for scoring and 64,894,758 did not. The persistent-growth screen found 73,466 qualifying windows across 16,324 billing NPIs in 2018–2023, plus 7,378 preliminary-2024 windows across 2,714 billing NPIs. Providers can appear in both periods. These are count-based screening results, not fraud determinations or distinct cases. They do not establish illegality, a payment loss, or independent corroboration. The screen requires a six-month baseline and three months of sustained growth; its exact integer threshold is defined in `hypotheses.py`.

The completed features are retained outside Git. Downstream corrections use verified ancestry adoption only when original predecessor identities, source bytes, reference payloads, policies and feature-producer code match. Models, evaluation and reviews have their own descendant manifests.

A subsequent operational validation under commit `8c1705c290d12706846be78dfdbcedd78afc9d41` verified unchanged feature-producer ancestry and completed scoring for 38 service-code cohorts (758,648 observations) before deliberate interruption. This is an incomplete, early-order operational check, not a representative evaluation or complete primary-population scoring run. At that point, full scoring, similarity and relationship-community execution remained pending. This was not a measured resource-budget failure. Original qualification and full features were checkpointed; that implementation resumed scoring at stage granularity and would restart its computations. The partial validation inventory and artifacts are retained in external storage as `partial-model-validation.json` and are not accepted as a complete score-stage manifest.

## December 10 execution update

The campaign at frozen code commit `948d9d3478538408e70df3b14dbd6a89898184b0` adopted verified qualification and rebuilt all 256 feature buckets. The new feature manifest is `1400ebcb1ed288246cb9e6f89a3dcecef54ae8f41d9e81d8d90030915610e879`: the same complete 129,684,323-observation population reconciles to 64,789,565 history-evaluable observations and 64,894,758 with insufficient history. Its stage measurement is 725.94 seconds and 6,608,175,104 bytes peak RSS.

That run completed scoring for all **10,437 service-code cohorts**, including **1,255 supported cohorts** and **9,182 explicitly unsupported cohorts**. All **60,910,298 eligible supported-cohort observations** were scored. The remaining 3,879,267 history-evaluable observations lack sufficient training-provider support. This score stage completed in 1,523.67 seconds with 2,990,489,600 bytes aggregate peak RSS, under score manifest `83d06cbc2ac8eb4277e37c9f35a11f15cc42e62f505ac0a98f191dfd811c0c75`. None of its cohort checkpoints was reused. The current implementation retains exact family-level checkpoints, improving on the historical stage-only restart behavior above.

These results supersede the earlier partial-scoring status; they do not change that attempt's provenance. Similarity and observed-community execution are accounted for separately in the [December acceptance record](../../implementation/1210_ACCEPTANCE.md). This adopted-qualification campaign is a warm run and does not establish the original cold combined performance target. Later source changes retain their own code identity and are not retroactively attributed to this national run.

The original December campaign terminated with `similarity_blocked` / `execution_cancelled` after its recorded wall allocation expired. The owned process was stopped manually because active supervision still checked only the monotonic deadline. Its complete features and scores remain retained; similarity, communities and subsequent stages did not complete. The follow-up enforces both clocks during active work. A read-only real-data replay of the I/O optimization matched all rows, matrices, similarity memberships and graph payloads in 18 selected family/month scopes; this verifies scoped equivalence and does not establish a complete new campaign.

## Current bounded-feature campaign

The final full-population attempt used frozen source commit `c3fdb2c6d7c139550db3a7176ff209436d34a299` and protocol `e9af82f52eef7ba7a3b6e2d4fce5a6a533734f943c4fa02dd5c6ad33834f65ae`. It adopted only the original verified qualification with its ancestry: 238,015,729 source cells reconcile to 229,765,307 selected cells and the exclusions above. References, features and scores were computed afresh. This is an adopted-qualification warm run, not a cold full-source qualification measurement. Scientific parameters, source/reference pins and resource limits were unchanged.

- **Features:** manifest `582b562e7d04101fd74cde3126b106045d3890ef7dd67c00d3fdcf24dd576772` completed all 256 buckets in 585.47 seconds of feature computation. Its 129,684,323 observations comprise 64,789,565 with sufficient history and 64,894,758 with insufficient history.
- **Scores:** manifest `b392568e0ffb6a12ab983486295749c58b4c755dd82875c283ca32e894b912a0` completed all 10,437 family units with zero reused checkpoints: 1,255 supported and 9,182 unsupported. It scored 60,910,298 observations; 3,879,267 additional history-evaluable observations lacked training support, making 68,774,025 observations not evaluable in total. Of the scored observations, 44,387,035 were unselected and 16,523,263 were selected as scored seeds. Supervised scoring took 1,541.11 seconds; models remain in shadow status.
- **Similarity:** manifest `0def2606ede520283a2bb756b64d0660a0612d88fc81d0757b843f56658c3873` completed 93,824 membership scopes in 1,279.54 seconds, with unavailable training transforms explicitly recorded. These are descriptive similarity scopes, not fraud clusters.
- **Communities:** attempt manifest `1b544372e51992ec0a8bef50402bb6c55369390391b6927bbe61b5a9aa63edc0` blocked after 914.28 seconds. A requested complete one-hop neighborhood contained 10,335 nodes and 10,590 edges, exceeding the frozen 10,000-node cap; the edge cap was 100,000. The neighborhood was not truncated to force a pass.

The CLI exited 2 with terminal campaign manifest `2ad04c79d58fe15536be3f76f42207226e29eb4e08456f7eab2d59ddc6d0978f`, reasons `communities_blocked` / `blocked_graph_budget`. Allocation wall elapsed was 4,348.917745 seconds (72.48 minutes), before the four-hour cutoff. The terminal result is retained externally as `1210-bounded-features-campaign-result.json`. No complete graph stage, assessments, evaluation, packages or successful campaign was produced. Earlier run identities and measurements above remain historical evidence.

No credible multi-provider fraud cluster or independently corroborated new fraud case has been established. The identification goal remains unmet. No provider accusation, model promotion, population precision/recall or financial recovery claim follows from these counts.

The remaining evidence needs are a qualified clinical service-family mapping; historical exclusion/reinstatement/waiver coverage; documented exact-NPI case identities and conduct intervals, including at least five observable held-out cases; and two distinct authenticated reviewers checking member-level evidence and plausible benign explanations. Missing evidence must remain unknown. The software can autonomously process and rank observations, but cannot fabricate those facts or reviewers.

Any future oversized-graph strategy must preserve the complete requested neighborhood and frozen policy; a policy change requires a new version. Trimming the graph or increasing a limit merely to force success is not acceptance. Authoritative source evidence, independent corroboration, genuine reviewer decisions and a measured operational pilot with publication, restore and performance checks remain required outcome gates. Issues #43, #45, #77 and #89 remain open.

The binding method is [the investigation design](../../design/TRYHARDER_INVESTIGATION.md), and operational instructions are in [the runbook](../../runbooks/tryharder-investigation.md). Per-story verification and limitations are recorded under `docs/implementation/TRYHARDER_01.md` through `TRYHARDER_12.md`. All original data, curated populations, fitted models and dossiers remain in configured external storage.
