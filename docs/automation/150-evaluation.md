# Offline pilot and shadow comparison

Use a new study ID. Preserve the [original review](../playbook/REVIEW.md), [threshold study](../playbook/THRESHOLD_STUDY.md) and historical showcase receipts. Keep all mappings, linked provider groups, timings and outcomes in controlled storage. A model score, a reviewer's agreement or a missing referral is never an outcome.

## Before assistance

1. Freeze source, rule and candidate versions, entity groups used in training, cutoff dates, authorized scopes, historical flagged share, sampling design and minimum counts. Use a disjoint later window and one observation per independent identity group. Mark historical exclusions explicitly. Use the existing study inclusion probabilities after collapsing related observations.
2. Enroll flagged, borderline, model-only and unflagged observations. Record both decisions in shadow and a prespecified subgroup. Capture comparable manual minutes per matched task, including correction and exception handling, before any assistance. Freeze these via `evaluation.freeze(protocol, sample, baseline)`. Store its body and digest read-only under the new study identifier. Use the strict Protocol, Sample and Minutes schemas in the module.
3. Record the assisted arm independently after baseline. Have a separate custodian attest the existing payer or independent audit findings, identity-group links, measurement provenance and protected sample before replay. Pass dated records with `finding`, `actor` and `received_at` from the restricted follow-up log. The API does not accept outcomes or timing data from clients.

## Replay and report

Run `evaluation.evaluate(frozen, outcomes, assisted)`. Freeze the result with its cutoff and digest. Late reports and later corrections cannot replace the known history. Conflicts remain unresolved. Data defects, explained observations, missing evidence and independently supported concerns are separate categories. Compare held-out periods through separate freezes. The study reports weighted flagged share against the reference, control misses, evidence coverage, subgroup losses, delivery delays, supported concerns per analyst-hour and explained flags. Raw counts are sample counts. Rate estimates use inverse inclusion probabilities and approximate 95% Wilson intervals based on the effective sample size. They are descriptive and rely on independently sampled groups.

Routine effort is one minus the weighted assisted-to-manual minutes ratio over complete matched pairs. Its approximate 95% interval uses paired linearization. Corrections and exceptions count in both arms. Sparse strata, missing outcomes, unmatched timings or a synthetic exercise prevent an effort claim. Inspect evidence quality and subgroup losses before considering a change. Even a favorable result is a recommendation for a separate governance review. Live promotion needs a signed decision and tested rollback evidence. There is no automatic retraining or promotion action.

The executable synthetic example in `tests/unit/automation/test_evaluation.py` demonstrates the input contract. Its timings and outcomes provide no evidence of real pilot performance.
