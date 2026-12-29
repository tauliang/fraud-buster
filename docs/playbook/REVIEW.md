# Comparing provider review queues

**Decision for the program integrity sponsor.** Keep both rankings in shadow pending a prospective review. The experiment asks whether changing the order of cases increases independently supported concerns per investigator-hour. The software tests use synthetic reviews. None of those outcomes counts toward the human pilot in #43 or #45. The 24 showcase examples are excluded.

## Reproduce the software checks

Use the locked backend, model dependencies, PostgreSQL tools and web dependencies from the [repository setup](../../README.md). Run these commands from the repository root.

```sh
PATH="$PWD/.venv/bin:$PATH" PYTHONPATH=src .venv/bin/python -m pytest -q \
  tests/unit/playbook/test_review.py tests/integration/playbook/test_review_packets.py
(cd web && npm run test -- run src/features/cases/IndependentReview.test.tsx)
```

The [end-to-end fixture](../../tests/integration/playbook/test_review_packets.py) builds local Parquet evidence, generates the campaign manifests and exercises an isolated control through authenticated HTTP requests, exports and PostgreSQL. It tests a third-person adjudication, time accounting, wrong identities and a damaged row map.

## Freeze a comparison

Use separate private operator storage and an isolated study schema. Investigators should only have access to neutral case materials. Keep selection manifests, OIDC identities, signed reviews and individual results out of Git and outside the shared UI. No graph or cluster assessment is needed.

For each archived release, supply the original investigation settings and the five complete campaign checkpoints from its build root. The naming convention is `<stage>-<protocol manifest ID>.json`. A later blocked graph does not invalidate complete earlier stages. Use the verified receipt from [screening intake](../runbooks/SCREENING_INTAKE.md) for the 24 showcase records. The operator must confirm its selection ID and the publisher release date against the retained originals.

The following example runs in the trusted Python operator environment. It reads a private JSON settings file with the investigation's `raw_root`, `build_root`, `artifact_root` and optional reference and resource settings. Assign `FS_PROTOCOL_ID`, `FS_STUDY_SETTINGS`, `FS_SHOWCASE_RECEIPT`, `FS_RELEASE_DATE`, `FS_DECISION_CUTOFF`, `FS_COHORT` and `FS_MAX_SECONDS` to the approved values first. The active-time limit applies to each top group separately. Set it before seeing the sample.

```python
import json
import os
from pathlib import Path
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.investigations.io import store_json, load_json
from fraud_buster.playbook.review import freeze_archive

def read(path):
    return json.loads(Path(path).read_bytes())

settings = read(os.environ["FS_STUDY_SETTINGS"])
root = Path(settings["build_root"])
protocol_id = os.environ["FS_PROTOCOL_ID"]
stages = ("protocol", "qualified", "references", "features", "scores")
release = {s: read(root / f"{s}-{protocol_id}.json") for s in stages}
assert release["protocol"]["manifest_id"] == protocol_id
rule = resolve_rule("R001", {"implementation_commit": release["protocol"]["transform_commit"]})
release.update(settings=settings, rule=rule, release_date=os.environ["FS_RELEASE_DATE"])
study = freeze_archive(
    [release], decision_cutoff=os.environ["FS_DECISION_CUTOFF"],
    max_seconds=int(os.environ["FS_MAX_SECONDS"]), cohort=os.environ["FS_COHORT"],
    showcase_receipt=read(os.environ["FS_SHOWCASE_RECEIPT"]),
)
handle = store_json(study, settings)
study = load_json(handle)
```

Keep the immutable handle and sample ID in a private study register. Additional archived releases can be passed alongside `release` in the list. Each needs its own matching files, storage roots and rule. Use the latest publisher release whose release date and complete campaign knowledge date both precede or equal the cutoff. Without a matching vintage the earliest available reconstruction is labeled retrospective and cannot pass. A historical service date alone does not establish source availability. Never backdate the archive, model, rules or reference inputs. Later corrections require a separate snapshot. The score manifest identifies the frozen models and scores. Later enforcement records do not enter selection or change previously pinned scores.

The procedure checks lineage and stored hashes, limits the evaluation period to the post-validation test months before 2024, and rejects training rows in the holdout. Unsupported rule settings stop replay. The configured evaluator and batch predicate must both require all nine months, three months strictly above four times the six-month median, and at least 100 lines in each of those three months.

- **Baseline** takes the 20 highest persistent-growth ratios after retaining one window per billing NPI.
- **Alternative** takes each provider's highest train-relative anomaly percentile. Within each code and volume band, providers are ordered by that percentile. Take the first provider of every band before any second provider, sorting each turn by decreasing percentile and breaking ties by observation ID. The two bands split at a baseline median of 100 lines. Stop at 20.
- **Borderline** takes the next ten providers outside both top groups. **Controls** use the frozen seed to sample ten remaining scored providers without any deterministic flag in the test period. A dated exclusion counts even when a provider has too little history for R001. Such a lead can neither enter the control group nor count as a new model discovery. Controls can have unresolved concerns.
- The plan retains exact observation, provider and documented-organization overlaps. Where ownership is unknown, accounting falls back to billing NPI. A provider with two different selected windows needs two separate reviews. One shared window receives one review pair. Each method is charged the full time it would require on its own.

## Admit and review

Use a trusted database connection, scoped operator principal and server settings with the case artifact root, allowed provider source roots and the [independent review authority](../design/INDEPENDENT_REVIEW_AUTHORITY.md). These parameters come from deployment configuration. Do not expose them through a registration endpoint.

```python
from fraud_buster.playbook.review_packets import admit_observation, intake_order
from fraud_buster.playbook.review_metrics import report_workload

for observation_id in intake_order(study):
    admit_observation(connection, operator, study, observation_id, server_settings)

report = report_workload(connection, administrator, study, server_settings)
```

The order mixes selections by opaque binding. Reruns reuse the original case. Each neutral version 2 dossier contains the nine monthly counts, baseline median, original publisher coordinates and a commitment to the exact sample and observation. No group, rank, trigger or anomaly score appears. A failed admission leaves a missing observation in the report. Repair the matching original file or artifact and rerun intake. Do not substitute another provider.

In **Case workspace**, the assignee triages and starts review, then starts an independent round with two distinct verified people. Each reviewer cites the packet, enters their rationale and active seconds from 1 through 86,400, and submits. Omit interruptions. Both opinions remain concealed until the pair is complete. A disagreement requires a distinct third person to record an adjudication. Timings are investigator-reported. The database records acceptance timestamps separately. Changes to evidence, authority or review basis exclude that observation while preserving time. Perform assisted work only after the independent round.

## Evaluate without changing operational decisions

The administrator needs the study data scope. A signed assessment is optional. Without it, two supportive decisions alone never count as independent corroboration. For the supported mechanism, a third investigator reviews both original decisions and an authoritative, exact-NPI, full-month, role-applicable historical exclusion fact known by the cutoff. A current snapshot or an inferred relationship is insufficient.

Supply a private `attestations` mapping from observation ID to operator-issued EdDSA JWT in `report_workload(..., attestations=attestations)`. The trusted issuer `fraud-buster-review-events` verifies the third person's authority and the relevance of the fact before signing. Use audience `review-corroboration-v1`, `iat` after disclosure, `exp`, `sub`, `person_id`, `sample_id`, `observation_id`, `round_id`, `bundle_id`, `fact_id`, `mechanism` set to `dated_exclusion_activity_context`, a substantive `rationale` and `review_seconds`. The verifier uses `FRAUD_BUSTER_REVIEW_PUBLIC_KEY` and current person bindings. Invalid signatures, mismatched scope or reviewer aliases fail verification. The software does not issue or infer attestations.

For each group, selected equals unavailable plus pending plus reviewed. Reviewed means two original opinions. Unresolved and data-defect counts are subsets of reviewed. Initial agreement and unresolved share divide by reviewed observations. Median seconds includes both first reviews and any adjudication or attested corroboration time. The hourly denominator also charges active time on incomplete, unresolved and excluded work. Closely related supported concerns count once per method. Missing review rates are null. Review yield cannot estimate fraud prevalence, improper payments or savings.

The alternative must improve hourly yield, meet the same prespecified time limit as the baseline, fill the observation and distinct-entity budgets, and pass the [existing promotion checks](../../src/fraud_buster/investigations/evaluation.py). These require adequate held-out cases without entity leakage, comparable independent reviews, at least one additional supported model-only concern and no reduction in supported yield. Missing evidence, synthetic inputs, retrospective reconstruction or incomplete support keeps the result in shadow. An exclusion already surfaced by the screen cannot establish incremental model value. Demonstrating an improvement may require a different independent source. A pass permits consideration of a pilot only. Stop the experiment by stopping intake and retaining the protected records. No live queue policy changes.
