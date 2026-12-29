# Would the stricter rule miss supported concerns?

This retrospective study compares the [two queues](COMPARISON.md). It has its own sample ID and never rewrites the [original 60-observation study](REVIEW.md). The decision to change a live rule is outside the experiment. A dated exclusion warrants investigation and cannot establish intent or a loss.

## Freeze before assigning work

Work in the protected operator environment. Use the API's trusted storage settings, the verified campaign directory and the existing 24-case showcase receipt. Give reviewers the hcpcs / Medicaid / billing / independent-threshold-review scope. Keep the threshold-evaluation scope with a separate analysis team. The comparison endpoint blocks dual-scoped identities. Never share the plan, mappings, artifact handles or attestations with reviewers. Keep all of them outside Git.

```python
from datetime import date
from fraud_buster.investigations.io import store_json, load_json
from fraud_buster.playbook.threshold_study import freeze, report
from fraud_buster.playbook.review_packets import admit_observation, intake_order

plan = freeze(campaign_root, settings=settings, showcase_receipt=receipt,
              cutoff=6, selection_date=date.today().isoformat(), seed=77,
              max_seconds=72000, queue_size=20, diagnostic_size=10,
              minimum_entities=20)
handle = store_json(plan, settings)
study = load_json(handle)
for observation in intake_order(study):
    admit_observation(connection, operator, study, observation, server_settings)

result = report(connection, administrator, study, server_settings,
                attestations=verified_tokens)
```

Register the handle and sample ID before intake. Use an empty dictionary for `verified_tokens` until a third person has verified the independent evidence. The study verifies campaign lineage, original and alternative configurations, release dates, feature bytes and the showcase receipt. The first end month pins every packet. A delayed change to the source, a stale packet or a later reference cannot silently replace it.

## Run two queues and three diagnostic groups

1. Remove all showcase providers and documented related entities before drawing. Without a documented group, use the billing ID. The study records the affected IDs privately and counts excluded episodes.
2. Take the same prespecified number of runs per queue. A seeded hash orders the runs by first observation. An unchanged first observation gets the same draw key in both methods. A split contributes multiple candidate runs to the frame. Collapse selected siblings to one original before review. For a parent with m runs, its chance of selection in n draws from N runs is 1 − C(N−m,n) / C(N,n). The private register stores the probability by multiplicity, selected runs, shortfalls, shared episodes and related entities.
3. Independently draw a fixed number of original parents from each of lost, retained and split. Diagnostics that overlap the queues reuse the pair of reviews. Their time counts in a queue only if the queue selected the parent. The combined lost-lead view deduplicates all sampled lost parents. Never project these sampled rates onto the full population.
4. Use the [independent review process and signed corroboration procedure](REVIEW.md). Both reviewers see the same nine original counts, median and pinned sources. The first pass omits the rule, selection reason, alternative membership, AI assistance and pending opinions. A separate adjudicator can resolve a disagreement. Both original opinions stay on record.
5. Stop each method when its fixed draw completes or the same active-time ceiling is reached, whichever comes first. Monitor the administrator report between admissions and rounds. Stop further intake at the ceiling. Do not replace missing, timed-out or unavailable work. The report charges submitted time for all work, including unresolved, repeated, excluded and shared work. If a submission takes a method over budget the comparison is ineligible.

A supported concern requires two original supporting opinions and a verified third-party attestation bound to the same sample, observation, round, packet and qualified fact. Count each related entity once per method. Selected equals unavailable plus pending plus reviewed. Disagreements and unresolved counts are subsets of reviewed. A missing stratum, incomplete review, missing corroboration, too few distinct entities, no support, zero time or an exceeded budget leaves hourly comparison unavailable. Synthetic demonstrations cannot measure benefit. Even a complete descriptive comparison cannot promote a threshold. #43 and #45 still require genuine investigator evaluation.

## Verification

On the February 9, 2026 release the 6× dry run excluded 170 original episodes. The eligible queues contained 37,524 and 16,483 runs. Of the original parents, 21,094 were lost, 16,377 retained and 53 split. With the settings above, eight queue selections overlapped and 30 diagnostic selections added 30 more originals, leaving 62 unique packets to review. One packet was rebuilt and verified against its source. No qualifying independent facts were available for the sample. No human review was conducted. Benefit remains unmeasured.

The local sample, comparison, replay and review suites passed 42 tests with 94.79% combined statement and branch coverage. PostgreSQL tests exercise an independently signed synthetic lost concern, protected exports, changed material, duplicate identities and stale submissions. The web tests cover precise partial shares in both the summary and monthly table.
