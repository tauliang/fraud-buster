# 97530 Deep Dive

**The historical Medicaid lead remains unresolved.** The servicing ID disappeared from every published line just as monthly counts rose sharply. The public release justifies a request for independent evidence. It cannot establish what services occurred, whether a payment was improper or whether anyone intended to mislead.

[Watch the captioned walkthrough](97530-Deep-Dive.mp4) · [Download English captions](97530-Deep-Dive.vtt) · [Read the transcript](#transcript) · [Review the acceptance checks](#acceptance-checks) · [Open epic #113](https://github.com/tauliang/fraud-buster/issues/113)

The 7 minute 38 second video uses 33 masked captures from the running browser application, with chapter titles and computer-generated narration. On GitHub, choose **Download raw file** for the MP4. The teal heading identifies the historical workspace. Amber headings identify two separate training cases. All analyst actions are demonstrations. Dollar amounts, clinical outcomes and independent reviews are simulated. Line numbers replace opaque training aliases on screen.

## What the historical replay established

On December 20, 2026, we checked the [February 9 HHS release](../../evidence/hhs-source-manifest.json), the saved primary 2018–2023 campaign and the original publisher file. The [protected replay record](../../deep-dive/SOURCE.md#masked-historical-result) lists each monthly count, source cell count, coverage and ratio. We verified the original release and all 512 campaign partitions. Preliminary 2024 results were excluded. One billing history met the selection rule for this code and first window end. Twelve publisher rows support the nine monthly totals.

June through November 2022 had 74, 83, 109, 50, 48 and 147 lines. All 511 had usable servicing IDs. December through February had 569, 1,065 and 805 lines. None of the 2,439 did. Each surge month exceeded 314 lines and met the 100-line minimum. The average of 813 was 10.36 times the six-month median of 78.5. The December increase over November alone was 3.87 times.

Two operators imported the episode into an isolated database. Both received the same unassigned case with one creation event. The recording server reverified the dossier in a fresh database and assigned the case to an exercise account. It masked the identifiers and disabled raw drill-down and restricted downloads. Two saved drafts and the recommendation brought this case to version 4. We exported the unresolved draft, ran the two simulations in separate databases, then reopened the historical case. It was still version 4, with one export, two open questions and no payment ledger.

## Repeat the walkthrough

Start with the [setup, isolation and reset instructions](../../deep-dive/RECORDING.md). The [browser test](../../../web/e2e/deep.spec.ts) runs the exception exercise with disposable PostgreSQL, the API and Chromium. It requires no HHS file. The historical path requires the pinned campaign archive, the original publisher release, the authorized operator and protected artifact storage. Never substitute the training dossier.

1. **Historical lead, 00:00.** In the assigned case, select December and February. In **Restricted evidence**, save a due date on each draft without asserting an access basis or payer. Choose **Seek records**, select both questions, enter an owner and reason and save. Create the draft export. Leave both findings open.
2. **Simulation A, 01:53.** Start the split exercise with a new case. On the servicing request, choose received, enter the exercise basis and register the first and second reporting editions in order. Compare submission, conversion and publication. Record a data defect citing the replay. Register claims and growth on the billing request. Eight reported lines represent the same eight units previously billed on two lines. The simulated ledger uses its own denominators.
3. **Simulation B, 03:01.** Open the default exercise in a new workspace. Receive both handoff editions, claims and growth. Select December and expand **Final line decisions**. Compare the reversal and replacement with the pair of matching paid lines. Freeze the default draw before receiving the clinical edition. Check the first three sampled aliases. One has unsupported units, one has conflicting evidence and one has a missing note. Twenty-four remain pending.
4. **Independent review, 04:42.** Assign the first examined line to exercise accounts `r2` and `r3`. Name `r1` as adjudicator. Switch accounts between opinions. Enter a billing error and supported service respectively, checking both amounts and citing the records. Sign in as adjudicator, record the difference between care and units and resolve the disagreement. As analyst, record the ID and billing decisions separately, including contrary findings. Inspect the conduct and urgent handoff controls without submitting either.
5. **Follow-up, 06:18.** Save **Continue review**, create the draft pair and inspect the redacted summary. Advance the exercise by 90 days and then one more. Receive the updated claims edition. Save a fresh recommendation and export. Advance another 89 days. Compare both checkpoints and retrieve the earlier draft again. No simulation updates the historical case.
6. **Historical lead, 07:19.** Confirm both questions still need records. Stop each temporary server and discard its database using the reset procedure.

### What remains outside this demonstration

A sponsor would need to approve the assessment. The proposed day 10, 20 and 30 milestones allocate 8, 20 and 12 staff hours respectively. Record actual effort separately. The 90 and 180-day clocks start only after both first opinions are disclosed.

Identify the contributing program, payer and custodian. Obtain authority to inspect conversion history, final payer decisions, effective rules, service and attendance records and alternative explanations. Resolve contradictions with independent review. A designated official decides whether to use the applicable program procedure. No outreach, referral or payment action occurred. Genuine investigator performance, financial benefit and intent remain unmeasured. Related work includes [#43](https://github.com/tauliang/fraud-buster/issues/43), [#45](https://github.com/tauliang/fraud-buster/issues/45), [#77](https://github.com/tauliang/fraud-buster/issues/77) and [#89](https://github.com/tauliang/fraud-buster/issues/89).

## Acceptance checks

The Python column reports branch-inclusive coverage from a passing focused run for each story. The UI columns report lines and branches from the corresponding Vitest runs. Vitest applies an 80% floor to statements, branches, functions and lines in each measured file. The last row uses the recording harness and the full UI suite. All timestamps refer to the MP4 above.

| Epic criterion and story | Video | Reproducible test and evidence | Python | UI lines / branches |
| --- | --- | --- | ---: | ---: |
| AC01 · #114 | 00:00–01:06 | [Replay and idempotent intake](../../../tests/integration/deep_dive/test_source_replay.py), [screen boundaries](../../../tests/unit/deep_dive/test_source_screen.py), [source](../../deep-dive/SOURCE.md) | 99.13% | 97.26% / 92.75% |
| AC02 · #115 | 00:00, 02:20 | [Two questions, effort, concurrent edits and closure](../../../tests/integration/deep_dive/test_questions.py) | 97.42% | 97.67% / 92.00% |
| AC03 · #116 | 01:06–01:53 | [Citations, blocked requests, supersession and revocation](../../../tests/integration/deep_dive/test_dive_requests.py), [registry](../../deep-dive/REGISTRY.md) | 97.92% | 100% / 98.75% |
| AC04 · #117 | 01:53–02:32 | [Multiple contributors, gaps and replay](../../../tests/unit/deep_dive/test_handoffs.py), [handoffs](../../deep-dive/HANDOFFS.md) | 97.42% | 100% / 96.36% |
| AC05 · #118 | 03:01–03:28 | [Reversal, replacement and incomplete chains](../../../tests/unit/deep_dive/test_payments.py), [payment contract](../../deep-dive/PAYMENTS.md) | 95.74% | 100% / 90.00% |
| AC06 · #119 | 02:32, 03:28 | [Splitting, expansion and duplicate checks](../../../tests/unit/deep_dive/test_volume.py), [growth evidence](../../deep-dive/VOLUME.md) | 94.54% | 100% / 95.38% |
| AC07 · #120 | 03:54–04:42 | [Reproducible samples, conflicts and rule versions](../../../tests/unit/deep_dive/test_clinical.py), [clinical checks](../../deep-dive/CLINICAL.md) | 96.11% | 100% / 92.00% |
| AC08 · #121 | 04:42–06:18 | [Concealment, disagreement and correction](../../../tests/integration/deep_dive/test_reviews_api.py), [review authority](../../deep-dive/REVIEWS.md) | 91.98% | 100% / 95.29% |
| AC09 · #122 | 06:18–07:19 | [Dated receipts, immutable drafts and failed redaction](../../../tests/integration/deep_dive/test_reports_api.py), [reports](../../deep-dive/REPORTS.md) | 93.67% | 100% / 94.18% |
| AC10 · #123 | 00:00–07:38 | [Launcher, transfer and access](../../../tests/integration/deep_dive/test_recording_server.py), [source isolation](../../../tests/integration/deep_dive/test_demo_fixture.py), [browser journey](../../../web/e2e/deep.spec.ts) | 95.05% | 99.46% / 95.16% |

## Local verification

The gate covers the full [Python package](../../../src/fraud_buster/deep_dive), [unit tests](../../../tests/unit/deep_dive), [API tests](../../../tests/integration/deep_dive) and [React panels](../../../web/src/features/deepDive). The server exercise and browser scenarios run only in the test harness. Production has no exercise clock or access-token endpoint.

| Check | Result |
| --- | --- |
| Fresh environment | Locked dependencies on Python 3.12.14 and Node 24.19.0. Fresh PostgreSQL 14.23 schema, upgrade from migration 018 to 020, repeat bootstrap and checksums passed. |
| Python | 1,752 passed at 94.37% branch-inclusive coverage. Five opt-in tests were skipped here and passed in Compose. Five additional launcher and access cases added after collection passed in the separate harness run below. |
| Investigation workflow | 141 tests passed with 98.32% coverage including branches. A separate nine-test harness check includes assignment transfer and 95.05% branch-inclusive coverage of the demo launcher and seed. |
| Web application | 214 tests passed across 33 files. Production build passed. Statements 98.25%, branches 95.16%, functions 97.72% and lines 99.46%. |
| Chromium | 16 scenarios passed. The new scenario checks unauthenticated and unassigned access, first-pass concealment, matching downloads after correction, no third-party browser requests and empty persistent browser storage. |
| Docker Compose | All five opt-in tests passed, including persistence, failure recovery, access denial and the compiled browser workflow. |
| Playback | Full decode of the 1920 × 1080 H.264 video and AAC narration passed. The MP4 includes 33 chapters and 137 caption cues. The source captures, script, captions and container tags were checked for identifiers and private paths. |

Follow the [locked development setup](../README.md#reproduce-the-checks-without-hhs-data) before running these commands at the repository root. Keep the database disposable. The opt-in lifecycle suite creates and tears down an isolated Compose project.

```sh
export PATH="$PWD/.venv/bin:$PATH" PYTHONPATH="$PWD/src"
export DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false
python -m pytest -q tests/unit/deep_dive tests/integration/deep_dive \
  --cov=fraud_buster.deep_dive --cov-branch --cov-fail-under=80
python -m pytest -q tests/integration/deep_dive/test_recording_server.py \
  tests/integration/deep_dive/test_demo_fixture.py --cov=tests.integration.browser.deep_demo \
  --cov=deep_fixtures.demo --cov-branch --cov-fail-under=80
python -m pytest -q --cov=fraud_buster --cov-branch --cov-report=term-missing \
  --cov-report=xml --cov-fail-under=80
(cd web && npm ci && npx playwright install chromium && npm run coverage && npm run build && npm run e2e)
checks=$(mktemp -d)
FRAUD_BUSTER_COMPOSE_ACCEPTANCE=1 FRAUD_BUSTER_ACCEPTANCE_PORT=18073 \
  python -m pytest tests/integration/deployment/test_lifecycle.py --basetemp="$checks/lifecycle" -q
ffmpeg -v error -xerror -i docs/playbook/demo/97530-Deep-Dive.mp4 -f null -
```

## Transcript

### 00:00 · One lead, two questions

Fraud Buster found a sharp break in one Medicaid billing history for service code 97530. We opened the lead in the case worklist. Two questions remain open. Where did the servicing provider IDs go, and what explains the increase in lines?

### 00:15 · What changed in the HHS data

Here is the historical HHS release. In the six baseline months, all 511 published lines had a usable servicing ID. In the next three months, zero of 2,439 did. Average monthly volume reached 10.36 times the earlier median.

### 00:33 · December source row

Select December. One published row accounts for 569 lines, up from 147 in November. Every December line lacks a usable servicing ID. These are service months. The public file cannot date a submission or tell us where an ID disappeared.

### 00:50 · Why the flag ends in February

January adds 1,065 lines and February adds 805. The screen needs three months above four times the baseline median. February completes that window. This retrospective flag cannot tell us how many visits occurred, or how much the program paid.

### 01:06 · Trace the reporting history

We saved the first draft for the source custodian. It covers June 2022 through February 2023. Ask for contributing programs, submission versions, conversion logs, rejections and publication filters. The payer is still unknown. No request has been sent.

### 01:25 · Ask for independent billing evidence

The second draft asks for claim histories, payment decisions, units and dated rules. We also need staffing records and clinical documentation. Only an approved reference can link that evidence. No such record is available here.

### 01:39 · Export the unresolved recommendation

We selected seek records and created a draft. This leadership summary shows two unresolved requests, zero lines checked and no verified amount. Remember version four. We will come back to it after two separate simulations.

### 01:53 · Simulation A · Trace the handoffs

We have switched to a synthetic training case. All records, reviewer actions and payments in this example are simulated. In these invented handoff logs, all 569 December lines arrived with usable IDs. The IDs disappeared at conversion.

### 02:09 · Replay a corrected mapping

A corrected version restores all 2,439 IDs. Look at the line count on the right. It does not change. The original mapping remains available for comparison.

### 02:20 · Keep the second question open

Back in the synthetic worklist, the analyst records a data defect for the identifiers. The volume question stays open. A corrected mapping alone cannot explain the billing increase.

### 02:32 · Test a benign explanation

Now use a small simulated ledger with its own counts. Two paid lines become eight, but covered units stay at eight. Service dates, recipients and net payments stay level. Grouping the lines by verified encounter brings the standardized count back to two.

### 02:47 · Look for evidence that could clear the biller

Dated software and bundling records support a change in line reporting. Some other records remain unavailable. That distinction helps the investigator document a plausible explanation without assuming every missing input is negative evidence.

### 03:01 · Simulation B · Reconcile the payment history

Here is a different simulation. Its records, dollar amounts and reviewers are fictional. In December, six submitted lines yield five paid lines totaling $400. Four service dates and twenty units describe different aspects of those payments.

### 03:16 · Follow a replacement

Look at line one. A $100 payment was reversed in full and replaced with $80. The reversal is already included. This chain contributes one $80 payment to the total.

### 03:28 · Measure the unexplained increase

This time, monthly units rise from eight to twenty. Twelve additional units remain unexplained in each of the three months. The staffing information is incomplete. We cannot rule out expansion.

### 03:39 · Test a possible duplicate

Lines one and two have separate paid histories. The recipient, date, code, modifiers, clinician and units match. Check for distinct encounters, a valid split or a later reversal before calling the second payment a duplicate.

### 03:54 · Freeze the sample

Before reviewing outcomes, the analyst saves the sampling seed, monthly draw and high unit threshold. Each month contributes up to two randomly selected lines. The targeted group also includes potential duplicates.

### 04:07 · Read the denominators

In this small simulation, all 27 paid lines meet the targeting rule. Eighteen are also in the random sample. Each line counts once in the distinct total. Three have been examined and 24 remain pending.

### 04:20 · Check care and units separately

For line one, treatment and attendance support care. The minutes in the record support fewer units under the dated exercise rule. Line two has conflicting evidence of a concurrent session. It remains disputed.

### 04:33 · Keep missing documentation unverified

For line three, the treatment note and minutes are unavailable. The next action is to obtain the note. Its absence alone cannot tell us whether the service happened.

### 04:42 · Assign independent reviewers

We assign two simulated reviewers and a separate adjudicator to the first line. The system checks verified identities and freezes the source versions, clinical references and payment history.

### 04:53 · Protect independent judgment

The first reviewer has already submitted. Here is the second reviewer’s screen. They can inspect the same payment and allowable amount. The first opinion and the reasons for selecting this line remain hidden.

### 05:05 · Reveal and resolve disagreement

Now both opinions are visible. The first reviewer sees a billing error. The second emphasizes that attendance supports delivery. Even with both amount checks recorded, the verified difference stays unavailable during disagreement.

### 05:18 · Adjudicate the simulated difference

The adjudicator concludes that care occurred and the documented time supports fewer units. Both original opinions remain visible. The simulated $80 net payment exceeds the $60 payer determination by $20. That checked difference applies to one line only.

### 05:35 · Record separate findings

The analyst records the reporting defect and the billing error separately, including the evidence against each explanation. Two other examined lines lack determinations. The $20 cannot be projected to the sample or to the real biller.

### 05:48 · What would justify further investigation

To document a concern about deliberate conduct, the analyst would need separate, dated evidence, such as an alteration or a repeated submission after a warning. The form also asks for contrary findings. We leave this decision unsubmitted.

### 06:03 · Document urgency without taking action

An authorized analyst can document urgency before review is complete. The handoff records scope, reason and unresolved items. A proposed escalation also requires an owner and program procedure. Fraud Buster sends no referral and changes no payment.

### 06:18 · Limit the leadership summary

The leadership draft shows the two simulated findings and the single checked difference. The restricted record preserves the reasons, disagreements and citations. The recommendation is to continue review.

### 06:30 · Follow up at day 90

We advance the exercise clock to day 90 after both first opinions became visible. The checkpoint uses only evidence that was available and received by that date. Claims version one is still current.

### 06:42 · A correction arrives on day 91

One day later, a corrected claim changes the payment. The prior $20 calculation remains visible as superseded. It no longer contributes to the current total. The analyst needs matching evidence and fresh verification.

### 06:56 · Preserve both exports

The revised summary shows the billing question contested and the verified difference unavailable. Both versions remain in the export history. The original downloads are unchanged.

### 07:06 · Check the day 180 history

At day 180, claims version two and one correction appear in the second row. The day 90 row still shows version one and zero corrections. This preserves what an investigator could have known at each deadline.

### 07:19 · Return to the historical lead

We are back in the historical HHS case. Version four is unchanged. Both questions remain open. The next step is to identify the contributing program and obtain authorized reporting, payment and clinical evidence. The public record establishes a lead. Fraud and financial loss remain unconfirmed.
