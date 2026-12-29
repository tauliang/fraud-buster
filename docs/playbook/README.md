# Fraud Playbook verification and decisions

[Fraud Playbook #96](https://github.com/tauliang/fraud-buster/issues/96) · [Verification story #101](https://github.com/tauliang/fraud-buster/issues/101) · [Aggregate replay](replay.json) · [Watch the five-minute demo and explore the data](demo/README.md)

**Use the growth timeline and peer comparison to decide what to check next.** Keep the alternative rankings out of the live queue and leave assisted drafting disabled. A reviewer still needs independent evidence to establish what caused a billing change. The software checks below cannot establish intent, improper payment, loss or savings.

| Story | Implementation and operator notes |
| --- | --- |
| [#97](https://github.com/tauliang/fraud-buster/issues/97) | [Open and verify an episode, its source coordinates and its peer comparison](EXHIBITS.md) |
| [#98](https://github.com/tauliang/fraud-buster/issues/98) | [Test competing explanations and apply the matching rules](PATTERNS.md) |
| [#99](https://github.com/tauliang/fraud-buster/issues/99) | [Freeze a workload, admit neutral evidence and measure review time](REVIEW.md) |
| [#100](https://github.com/tauliang/fraud-buster/issues/100) | [Run a controlled comparison of the template and assisted draft](DRAFTS.md) |
| [#101](https://github.com/tauliang/fraud-buster/issues/101) | [Repeat the checks and inspect decisions](#what-the-data-supports) |

## Fraud Playbook II

[Epic #103](https://github.com/tauliang/fraud-buster/issues/103) extends the review workflow. Leave R001 at 4×. The historical replay measures lead volume. Evidence on investigator time and the quality of decisions still requires authorized human review.

| Story | Where to start | Availability |
| --- | --- | --- |
| #104 and #105 | [Coverage in each of nine months](ATTRIBUTION_UI.md) | Expand a new growth exhibit. Older exhibits disclose missing history. |
| #106 | [Replay 4×, 5×, 6× and 8×](THRESHOLDS.md) | Offline, with a verified archive |
| #107 | [Inspect lost, retained and split episodes](COMPARISON.md) | Runs, with operator configuration and a separate scope |
| #108 | [Compare the two queues with blinded evidence](THRESHOLD_STUDY.md) | Study intake and reporting are available. No demonstrated benefit yet. |
| #109 | [Record independent evidence at 90 and 180 days](FOLLOWUP.md) | Apply migration 018. An operator must approve each source finding. |
| #110 | [Investigate changes in alert rates](ALERT_RESEARCH.md) | Fixed checklist available offline. Optional assistance remains disabled pending a controlled trial. |

## Reproduce the checks without HHS data

Start at the root of a clean checkout of the revision under review. Use uv 0.12.22, Python 3.12.14, Node 24, npm and PostgreSQL 14 tools including `initdb` and `pg_ctl` on the path. The [development guide](../implementation/LOCAL_DEVELOPMENT.md) and [browser guide](../../web/README.md) cover platform setup. The tests use temporary storage, synthetic identities and a local test responder. They need no investigator accounts, live inference service or private files.

```sh
git rev-parse HEAD
git status --short
uv python install 3.12.14
uv sync --locked --python 3.12.14
uv pip install --require-hashes -r requirements/models.lock
uv pip check
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH="$PWD/src"
export DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false
unset FRAUD_BUSTER_TEST_DATABASE_URL FRAUD_BUSTER_DRAFT_TRIAL_FILE FRAUD_BUSTER_COMPOSE_ACCEPTANCE
python -m fraud_buster.playbook.verify --synthetic
```

Expect a single JSON document. Two flagged windows form one episode. One other biller has a complete history, one has a gap and neither qualifies as above four times the median. There is one eligible turnover example. The fixture has no training sample, so all three later scores are missing. The review result is `shadow`, the draft comparison is `unavailable` and `draft_enabled` is false.

## Run the regression suites

Use the same shell. The backend command preserves the separately installed model lock. Run the focused and full suites consecutively. Playwright starts its own local API and PostgreSQL cluster and needs ports 8081 and 5173.

```sh
python -m pytest -q tests/unit/playbook tests/integration/playbook --cov=fraud_buster.playbook --cov-branch --cov-report=term-missing --cov-fail-under=80
uv run --locked --no-sync python -m pytest --cov=fraud_buster --cov-branch --cov-report=term-missing --cov-report=xml --cov-fail-under=80 -q
(cd web && npm ci && npx playwright install chromium && npm run coverage && npm run build && npm run e2e)
```

With Docker and Compose v2 running, exercise real container startup, restart, persistent storage, failure recovery, access controls and the compiled UI in a disposable project. This is a separate check. The regular suite skips these tests.

```sh
checks=$(mktemp -d)
FRAUD_BUSTER_COMPOSE_ACCEPTANCE=1 FRAUD_BUSTER_ACCEPTANCE_PORT=18073 \
  python -m pytest tests/integration/deployment/test_lifecycle.py --basetemp="$checks/lifecycle" -q
```

### Local results

The implementation starts from `35dbc9c`. The four implementation commits are `a1d50c0`, `ddfb0c9`, `2686e34` and `d3f4972`. The fifth commit contains this report, the verification command and the browser check of a neutral control. Use `git log -1 --format=%H -- docs/playbook/replay.json` to identify the verification revision. Local tools were Python 3.12.14, uv 0.12.22, PostgreSQL 14.23, Node 24.22.3 and Chromium headless shell build 1248. [CI](../../.github/workflows/ci.yml) uses Node 24.19.0 and installs the Playwright browser.

| Check | Observed result |
| --- | --- |
| Full Python suite with branches | 1,522 passed, 5 opt-in Docker tests skipped, 136 warnings, 92.92% coverage with branches. No test failures. |
| Playbook package with branches | 87 passed, 96.46% coverage. This run covers the final change to cross-code control selection, added after the full suite started. It measured 98% for `patterns.py`. Counts overlap. |
| Docker lifecycle | 5 passed in a separate run. |
| Browser coverage | 156 tests passed across 21 test files. All 25 included source files cleared 80% in each measure. |
| Browser build and end-to-end suite | Production build succeeded. All 12 Chromium workflows passed against FastAPI and PostgreSQL. |

| Browser measure | Overall | Lowest file |
| --- | ---: | ---: |
| Statements | 98.01% | 91.80% |
| Branches | 94.20% | 83.33% |
| Functions | 97.50% | 84.61% |
| Lines | 99.60% | 97.05% |

The [playbook integration tests](../../tests/integration/playbook) verify admission, reconstruction, tampering, historical corrections, authenticated review, revoked access, stale inputs and invalid citations. The [provider walkthroughs](../../web/e2e/standalone.spec.ts) expand an episode, follow a source coordinate and exercise two reviewers on an isolated control. They check that a pending opinion stays out of the UI and both frozen exports. The [draft walkthrough](../../web/e2e/drafts.spec.ts) exercises acceptance and discard after review and checks that the case remains unchanged.

## Replay the saved campaign locally

This optional check uses the [saved investigation](../implementation/1210_ACCEPTANCE.md#current-full-data-attempt). Set `CAMPAIGN_ROOT` to the **external** directory containing `build_root` and `artifact_root`. This is different from `HHS_DATA_ROOT`, which holds raw publisher files. The replay reads the frozen protocol and feature manifests and 256 objects each for monthly features, observed links and rule candidates. It does not require a running application, production database or network access. Allow headroom beyond the 2 GB DuckDB limit and up to 20 GB of private temporary disk for spill. Use local storage with restricted access.

```sh
export CAMPAIGN_ROOT=/absolute/path/to/saved-campaign
out=$(mktemp -d)
python -m fraud_buster.playbook.verify --root "$CAMPAIGN_ROOT" > "$out/replay.json" &&
  diff -u docs/playbook/replay.json "$out/replay.json"
```

The repeat run produced a byte-for-byte match. A matching replay exits zero and produces no diff. Retain the command, Git revision and private results together. The command checks the pinned manifest identities, protocol configuration, file counts, byte sizes and each object’s SHA-256. Each partition-set hash is SHA-256 over the binary object digests in manifest order. The [aggregate result](replay.json) records the publisher digest from the protocol, historical transformation commit, R001 rule and configuration hashes, training parameters, exclusions and comparison counts. The original source is checked separately when reconstructing evidence. The verifier never reads investigators’ cases. Its empty-review and empty-trial results demonstrate the default behavior.

### What the data supports

The [publisher release](../evidence/hhs-source-manifest.json) is dated February 9, 2026. The campaign used information as of October 20, 2026. The screen compares six complete baseline months with the next three. Every later month must exceed four times the baseline median and contain at least 100 released lines. A missing month prevents evaluation. The primary analysis ends in December 2023.

| Comparison | Observation and limit | Decision and accountable role |
| --- | --- | --- |
| [Growth episodes](EXHIBITS.md) | 73,466 windows reconcile to 37,694 episodes across 16,324 billing NPIs. The timeline joins consecutive flags for the same biller, code, rule and source version. | **Retain as context.** Payer operations should compare service dates with submission batches before escalating. Fewer rows do not establish time saved. |
| T1021 peers | For September 2021 through May 2022, 0 of 87 complete peers cleared the strict ratio in all three months. The comparison excludes the subject, ignores the volume floor and reports 98 incomplete histories separately. | **Retain as context.** A program analyst needs geography, patient mix and reporting rules before interpreting the difference. |
| Servicing identity and model ranks | 6,828 flagged end months had a single source cell and no usable servicing NPI. The new exhibit reports zero coverage and unavailable provider concentration. With seed 77 and 408 T1021 training observations through 2020, 2,330 of 2,438 later percentiles changed in 2021–2023. Mean absolute movement was 2.74 percentile points with zero missing scores. | **Retain the corrected display. Defer the ranking change.** The model owner needs a higher supported yield under equal workload. Movement alone measures sensitivity. |
| [Code substitution](PATTERNS.md) | One of three complete synthetic billers shifted between codes within a stable family. Compare two three-month blocks with 5% tolerance and check for common changes. No validated national mapping was supplied. | **Defer.** The coding lead needs effective-dated policy, service records and any consolidation history. |
| Servicing turnover | Of 37,694 first windows, 6,264 met all identity, reconciliation, self-link and block-size requirements. Complete turnover occurred 42 times between baseline blocks and 16 times at growth onset. One episode had both. | **Defer.** The enrollment administrator needs dated rosters and independent matched observations. The baseline count exceeds the onset count. A biller flagged under one code cannot become a control under another. |
| Synchronized changes | One of three synthetic hubs showed a repeated change. Check uncommon links against similar-degree hubs, 99 date shuffles and reporting-wide shifts. The full national network remains unverified. | **Defer.** The payer reporting team needs complete neighborhoods and independent batch logs. A shared identifier cannot establish coordination. |
| [Equal-workload ranking](REVIEW.md) | 60 unique retrospective observations, zero completed investigator pairs. Agreement, time, unresolved share and supported concerns per reviewer-hour are unavailable. | **Keep in shadow.** The program integrity sponsor needs complete blinded reviews, independent corroboration and a gain in hourly yield within the same budget. |
| [Cited summary and records request](DRAFTS.md) | Zero matched human trials with live inference. Time savings, corrections, unsupported statements and citation error rates are unavailable. The model may choose a question. Application code renders facts and citations. | **Keep disabled.** The investigation lead must review matched public tasks against the fixed template. Require lower median time, complete pairs and zero safety failures. A fabricated citation or unauthorized disclosure blocks release. |

### Why the preliminary data cannot settle the turnover question

Keep the **7,378 preliminary 2024 growth windows** separate. The September–December endpoints allow all nine months to fall after development. After excluding prior billers, 14,377 windows remained, including 22 first flags. Of those windows, 646 lacked complete identity, 6,191 had self-links and 4,541 lacked sufficient partners. Only four of the 2,999 eligible windows were flagged. Every one shared a servicing identity with development. After identity exclusions and deduplication, 18 controls and zero independent flagged windows remained. Matching by exact code, end month, coverage and baseline volume within 10% yielded **zero pairs**. Rates and uncertainty intervals are unavailable. This release was already screened and cannot serve as an independent validation set.

### Reproduce the review sample

Use the [private workload procedure](REVIEW.md#freeze-a-comparison) with the archived settings, original showcase receipt and matching protocol, qualification, reference, feature and score checkpoints. The read-only check stopped before saving a study handle or admitting any observations. The score manifest was `b392568e0ffb6a12ab983486295749c58b4c755dd82875c283ca32e894b912a0`. For the local feasibility check, use the following parameters after setting `FS_STUDY_SETTINGS` and `FS_SHOWCASE_RECEIPT` to private file locations.

```sh
export FS_PROTOCOL_ID=e9af82f52eef7ba7a3b6e2d4fce5a6a533734f943c4fa02dd5c6ad33834f65ae
export FS_RELEASE_DATE=2026-02-09 FS_DECISION_CUTOFF=2023-12-31
export FS_COHORT=retrospective FS_MAX_SECONDS=72000
```

The cutoff precedes publication. The 20-hour limit per top group is illustrative. Actual time remains unmeasured. The 2022–2023 selection excluded all 24 showcase providers. It yielded 20 baseline, 20 model, 10 borderline and 10 controls from 239,705 eligible controls. The top groups shared no observations, providers or documented identity groups. The same inputs reproduced the same study ID on a second run. Four neutral packets, the first in each group, passed reconstruction and verification against the original publisher file in private temporary storage. The original T1021 rows also reproduced the peer counts above. These were evidence checks only. No study cases were written to a shared database. Genuine outcomes require separate authorization, two people per observation, a dated independent record and a signed corroboration assessment. An existing deterministic lead cannot count as an incremental model discovery.

## Troubleshooting and rollback

- **Missing files, unexpected counts or a digest mismatch.** Stop the comparison. Check the external root, restore the exact archived objects and rerun. Never combine releases, fill absent months with zeros or trim the comparison to fit.
- **Resource limits.** A repeat run hit the original 1 GB DuckDB limit. The verifier now releases the first pass before matching and uses two threads with a 2 GB limit. Set `TMPDIR` to a private volume with free space. An incomplete comparison provides no validation.
- **Local tests.** Put the PostgreSQL 14 tools on the path. Reserve the listed ports. The initial Python collection found duplicate module names, resolved by packaging the playbook tests. The first Compose browser run lacked its expected Chromium executable. Install the locked browser or set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to a compatible local executable for both suites.
- **Stop a trial.** Unset `FRAUD_BUSTER_DRAFT_TRIAL_FILE` and restart the API. Stop study intake. Preserve migration 017, its append-only audit records, evidence versions and signed reviews. Reopen the original version 1 dossiers for the existing demonstration. Keep version 2 records with a compatible reader.
- **Before publishing.** Review `git diff --check origin/main`, `git diff --name-status origin/main` and `git status --short`. Inspect additions for source rows, provider outputs, private reports, credentials, prompts copied from source material and local paths. Keep browser traces, downloads and study records out of Git. The committed replay contains aggregate counts and hashes only.

The [human pilot](../runbooks/pilot.md) remains subject to [#43](https://github.com/tauliang/fraud-buster/issues/43) and [#45](https://github.com/tauliang/fraud-buster/issues/45). [#77](https://github.com/tauliang/fraud-buster/issues/77) and [#89](https://github.com/tauliang/fraud-buster/issues/89) retain the separate requirements for complete search coverage and independent corroboration. Any payment conclusion needs payer-specific adjudication, adjustments and reversals.
