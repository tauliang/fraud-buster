# Exception-driven investigation · 97530 and 97110

[Watch the narrated review](Exception-Driven.mp4) · [Captions](Exception-Driven.vtt) · [Transcript](Transcript.md) · [Interactive review cards](Review.html) · [Local test record](Verification.md)

[Watch OIG Deep Dive](oig-deep-dive/README.md) to follow O06 and O03 through the separate exclusion review workflow.

**The historical case remains open.** In the HHS Medicaid release, 5,315 of 5,363 lines across two procedure codes lacked a servicing identifier in December 2022 through February 2023. Publication data alone cannot distinguish a reporting defect from unsupported billing. A released line does not establish that a service occurred, a claim was paid or a loss was incurred.

The video uses masked captures of the local case workspace and separate cards derived from test results. Download Review.html and use the arrow keys to inspect the results offline. The analyst and reviewers in this demonstration are test accounts. The historical replay used no private payer ledger, live model, outreach or external service.

## Historical evidence

| Procedure | Released lines | Usable servicing ID | Missing ID |
| --- | ---: | ---: | ---: |
| 97530 | 2,439 | 0 | 2,439 |
| 97110 | 2,924 | 48 | 2,876 |
| Combined | 5,363 | 48 | 5,315 |

The [masked historical receipt](publisher.json) agrees with the [previous comparison](../../intelligence/REPLAY.json). Starting from the original Parquet file, the replay checks its SHA-256, selects a unique first qualifying 97530 window before comparing volumes, pins the source cells and discovers the companion code using the existing procedure history. It recomputes both comparisons. The six baseline months run from June through November 2022. The read cutoff is October 20, 2026. Later information stays separate.

This is a targeted reconstruction of one release. The archived campaign partitions were unavailable locally. This run does not reproduce the nationwide flag count, replace the frozen study or change the original 24-case intake. Use the [archived campaign instructions](../../deep-dive/SOURCE.md) for population-level checks.

**What requires a person.** Verify the records custodian and authority for both proposed requests. Obtain submission, conversion and publication logs for the identifier question. Separately reconcile final claims, reversals, encounter records, units, modifiers and service documentation with the payer. Compare against legitimate growth and reporting changes. An independent reviewer must resolve any disagreement before relying on a disputed line. No financial outcome was verified.

## Repeat the approved run

Use the [local development environment](../../implementation/LOCAL_DEVELOPMENT.md), Python 3.12, PostgreSQL tools on PATH and the locked dependencies. Run from the checkout root. Use private storage outside the repository and a read-only mount containing the February 9, 2026 [HHS release](../../evidence/hhs-source-manifest.json). Keep the raw file, underlying dossier, logs and service credentials off GitHub.

~~~sh
umask 077
unset FRAUD_BUSTER_TEST_DATABASE_URL
export HHS_DATA_ROOT=/absolute/path/to/private/raw
FRAUD_BUSTER_APPROVED_REPLAY="$HHS_DATA_ROOT" .venv/bin/python -m pytest -q -s --tb=short tests/integration/automation/test_replay.py::test_publisher
~~~

The command creates a disposable PostgreSQL schema and private artifacts. Set TMPDIR and pytest’s temporary directory to a private local volume when working with approved records. It submits the same case twice and verifies one effective packet. The only published output is an aggregate receipt. Stop on a digest, uniqueness or comparison failure. Restore the approved bytes and retry. Never edit the expected counts to fit a newer release. The [watcher guide](../surveillance.md) describes the separate scheduled path for a ready catalog channel. That path requires preconfigured publication, identity, routing and records policies.

To inspect a historical case interactively, follow the [recording server guide](../../../tests/integration/browser/deep_demo.py) with a private validated bundle and set FRAUD_BUSTER_EXCEPTION_DEMO=1. The server binds to loopback and filters the historical drill-down. Open Cases, select the historical review and scroll to Investigation packet. Compare the two procedure rows, expand Service volume, open an exhibit, inspect both proposed requests and follow a citation from Draft investigation brief. Keep the historical request unsent.

## Synthetic exercises

~~~sh
.venv/bin/python -m pytest -q -s tests/integration/automation/test_journey.py tests/integration/automation/test_delivery_guards.py tests/integration/deep_dive/test_exception_demo.py
cd web
npm run e2e
~~~

The [workflow receipt](journey.json) shows two failed source attempts, two qualifying windows, one assigned case and three replays. It records a tracked internal draft, an overdue request and one escalation. Two private opinions disagreed and nobody approved a finding. The separate [scenario receipt](simulated.json) contains four independent cases.

| Exercise | Result | Required intervention |
| --- | --- | --- |
| A · Mapping repair | IDs return under both codes. The published volume stays the same. | Obtain the supporting service records. |
| B · Replacement | One 97530 root ends under 97110. Two qualifying 97110 roots remain. A separate same-day 97530 service is excluded. | Verify the possible repeat with payer and encounter evidence. |
| C · Disagreement | The first opinion remains private until the second submission. The disputed amount stays unverified. | An independent adjudicator must resolve the conflict. |
| D · Correction | A later edition affects volume and preserves the identifier review. The overdue task is not duplicated. | Verify the revised record before relying on an amount. |

The [browser test](../../../web/e2e/automation.spec.ts) signs into an isolated synthetic case. It verifies the packet, a competing explanation, a draft brief and reviewer isolation. The test server is never part of the production API.

## Pilot scorecard

The [metric definitions](../151-metrics.md), [manual baseline protocol](../surveillance.md) and [independent evaluation](../150-evaluation.md) specify denominators and exclusions. Status below applies to this demonstration only. No representative human pilot or independent financial measurement has been performed. The historical wall time of 114.53 seconds includes reading the release and repeat delivery. It cannot be used as analyst time saved.

| Measure | Target | Evidence and status | Follow-up owner |
| --- | ---: | --- | --- |
| Ingestion and validation | 100% | Unmeasured across feeds. The pinned source passed and simulated failures surfaced. | Data operations must reconcile all expected releases. |
| Screening | 100% | Met on the synthetic fixture. Both eligible windows ran. Eight of ten windows lacked history. | Detection lead must repeat on the approved population. |
| Consolidation | 95% | Unmeasured. Two synthetic alerts grouped correctly in one case. | Review lead must adjudicate missed duplicates and false merges independently. |
| Preliminary evidence | 90% | Missed on the historical case. Five of ten eligible exhibits were available. | Evidence lead must approve missing sources. |
| Hypothesis execution | 80% | Missed on the historical case. Two of thirty ran. Twenty-eight lacked evidence. | Clinical and data leads must supply missing denominators, logs and records. |
| Usable requests | 95% | Missed on the historical case. Both drafts exist but neither has a verified custodian and access basis. | Records lead must verify authority and ownership. |
| Deadline monitoring | 100% | Unmeasured over real time. The overdue fixture produced one escalation. | Operations must compare the schedule to a complete deadline ledger. |
| Brief preparation | 90% | Met on the single historical packet. One cited template prepared. | Review lead must audit citations across a representative sample. |
| Quality assurance | 95% | Met in the synthetic journey. All 13 applicable checks ran and three were excluded. | Quality lead must independently check missed issues and exclusions. |
| Routine analyst effort | 70–85% reduction | Unmeasured. No matched baseline, correction minutes or investigator cohort. | Evaluation lead must freeze comparable groups and report uncertainty and quality together. |

## Acceptance index

The [verification record](Verification.md) lists the commit and coverage gate for each story. Each test link below points at executable evidence for its corresponding criterion in [epic #137](https://github.com/tauliang/fraud-buster/issues/137).

| Criterion | Implementation and demonstration | Evidence |
| --- | --- | --- |
| AC01 · #138 | [Publication, failure recovery and rollback](../surveillance.md) | [Watcher](../../../tests/integration/automation/test_surveillance.py) and [concurrent delivery](../../../tests/integration/automation/test_delivery_guards.py) |
| AC02 · #139 | [Case grouping and correction](../intake.md) | [Intake](../../../tests/integration/automation/test_intake.py) |
| AC03 · #140 | [Evidence assembly](../packet.md) | [Exhibit integrity](../../../tests/unit/automation/test_packet.py) and [authorization](../../../tests/integration/automation/test_preparation.py) |
| AC04 · #141 | [Alternative explanations](../hypotheses.md) | [Independent checks](../../../tests/unit/automation/test_hypotheses.py) |
| AC05 · #142 | [Unsent requests](../requests.md) | [Field rules](../../../tests/unit/automation/test_requests.py) and [human save](../../../tests/integration/automation/test_request_routes.py) |
| AC06 · #143 | [Reconciliation](../payments.md) | [Payment roots](../../../tests/unit/automation/test_payments.py) and [human determination](../../../tests/integration/deep_dive/test_payment_routes.py) |
| AC07 · #144 | [Scoped relationships](../links.md) | [Relationship audit](../../../tests/integration/automation/test_links.py) |
| AC08 · #145 | [Assignment](../routing.md) | [Roster](../../../tests/integration/cases/test_routing.py) and [inbox](../../../tests/integration/deep_dive/test_task_inbox.py) |
| AC09 · #146 | [Deadlines](../deadlines.md) | [Escalation](../../../tests/integration/cases/test_deadlines.py) and [protected clocks](../../../tests/integration/deep_dive/test_deadline_clock.py) |
| AC10 · #147 | [Selective reassessment](../reassessment.md) | [Reassignment](../../../tests/integration/cases/test_reassessment.py) and [changed dependencies](../../../tests/integration/deep_dive/test_dependency_change.py) |
| AC11 · #148 | [Preflight](../148-quality.md) | [Control rules](../../../tests/unit/automation/test_quality.py) and [server enforcement](../../../tests/integration/automation/test_preparation.py) |
| AC12 · #149 | [Cited drafts](../149-brief.md) | [Fallback](../../../tests/unit/automation/test_brief.py) and [attestation](../../../tests/integration/automation/test_brief_routes.py) |
| AC13 · #150 | [Evaluation](../150-evaluation.md) | [Independent controls](../../../tests/unit/automation/test_evaluation.py) |
| AC14 · #151 | [Supervisor views](../151-metrics.md) | [Scoped dashboard](../../../tests/integration/automation/test_metrics_routes.py) |
| AC15 · #152 | [Historical walkthrough](Exception-Driven.mp4) | [Publisher](../../../tests/integration/automation/test_replay.py), [unattended intake](../../../tests/integration/automation/test_journey.py) and [distinct simulations](../../../tests/integration/deep_dive/test_exception_demo.py) |
