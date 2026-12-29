# Following up after independent review

A payer can correct a service record months after an investigator reviews a lead. Open **Evidence follow-up** under **Independent first-pass review** to compare that later evidence with the original opinions. A supported concern still needs investigation. Public counts, reviewer agreement and an AI summary cannot independently establish fraud or loss.

## What the dates mean

The decision clock starts when PostgreSQL records disclosure of the two first opinions in a review round. Later adjudication, a refreshed screen and a correction all leave that timestamp intact. The follow-up uses UTC and adds 90 and 180 elapsed days. It sends no reminders or requests.

Each checkpoint uses the earlier of its due time and the server clock. A record counts only when **both** its independent availability and its actual receipt in Fraud Buster are at or before that cutoff. Receipt occurs when the assignee links the record. The effective dates describe the service period. For example, a correction published on day 91 for an older claim first appears in the day-180 view if linked by then. A day-80 publication linked on day 181 appears only in the current view.

The denominator is the number of frozen records-request questions. A round without requests contributes one case-wide question. Pending means independent data is missing. Unresolved includes inconclusive records and conflicting sources, which stay visible for review. The remaining dispositions are explained, data defect and independently supported. The counts sum to the denominator. Before a due date the checkpoint is pending. Afterward it remains due until every question has a conclusive answer **within that cutoff**. A later correction cannot complete a missed checkpoint retroactively. The current view can still change.

## Prepare a private trial

1. Apply [the repository migrations](../../migrations/018_followup.sql) through 018 to an isolated schema with the existing migration runner. Configure the shared API with OIDC and `FRAUD_BUSTER_PERSON_AUTHORITY_FILE` as in the [review protocol](REVIEW.md). Use a synthetic provider case with two distinct attested reviewers and a current, disclosed round. Keep the case assigned.
2. The operator verifies the independent payer or audit record against the question, source, service period and release date outside the app. Give each original finding one stable, globally unique `finding_id` across republications. Use opaque source handles that can be resolved in the protected source system. Do not enter claim text, names or patient identifiers. Reject evidence that merely restates the review or the model.
3. Mount a private, operator-managed JSON file read-only to the API process. Set `FRAUD_BUSTER_FOLLOWUP_FILE` to its absolute path before starting the service. The service rereads up to 2 MiB and 512 approved records on each admission or view. Update the file atomically. Without a valid file, new admissions are unavailable. Authorized history and exports remain available.
4. Replace the synthetic example IDs with the case ID and current round ID from `GET /v1/cases/{case_id}/independent-reviews`. Use a request ID from that round's frozen evidence requests, or `case` when there were none. Set the source scope to the four exact values the investigator may access. Preserve the classification `synthetic` throughout a trial.

```json
{
  "contract_version": 1,
  "findings": [{
    "classification": "synthetic",
    "case_id": "00000000-0000-4000-8000-000000000001",
    "round_id": "00000000-0000-4000-8000-000000000002",
    "question_id": "case",
    "authority": "payer",
    "finding_id": "payer-a.adjudication-42",
    "source_record": "ledger-17",
    "version": "1",
    "effective_start": "2018-01-01",
    "effective_end": "2018-12-31",
    "available_at": "2019-02-01T00:00:00Z",
    "scope": {
      "dataset": "demo-remittance",
      "cohort": "fictional",
      "program": "Medicaid",
      "provider_role": "billing"
    },
    "outcome": "unresolved"
  }]
}
```

5. Sign in as the assigned investigator, open the case and select **Open evidence follow-up**. Review the source, dates and question, then choose **Link ledger-17 v1**. To test a correction, replace the approved entry with version `2`, add `"supersedes": "1"`, set a later availability timestamp no later than now, use source record `ledger-18` and change the outcome to `explained`. Refresh and link version 2. The first version stays in **Evidence history**. A retry or republication of the same version contributes no additional finding.
6. For an independent second source, use a different finding and source ID, omit `supersedes`, and use authority `independent_audit`. A contradictory `data_defect` or `independently_supported` disposition flags the question as unresolved. Corrections must reference the latest version of the same finding, authority and question. The ledger supports 512 admitted versions per round.

## Access and audit

Every view, link, replay and export checks the current review role, verified identity, case permissions, original review scopes and all linked evidence scopes. A stale or undisclosed round cannot accept follow-up. Only the assignee can link an approved record. The file is a trust boundary. Its custodian must verify independence and reserve `investigator` for authorized real evidence. The service rejects mixed histories and investigator records on fictional scopes. Run synthetic trials in a separate schema.

The protected route is `/v1/cases/{case_id}/independent-reviews/{round_id}/followup`. A GET returns the current report. A POST accepts only the current `expected_version` of the case and an approved `evidence_id`. The actor and receipt time come from the server. **Export follow-up JSON** uses GET on the same route with `/export` appended. The separate export includes recorded history, checkpoint sources, cutoffs, counts, original opinions, a material hash and an audit receipt. It excludes unlinked candidates. Treat downloads as restricted case data and store them outside Git.

The append-only `followup_access` table records the receipt ID, action, round, investigator, time and snapshot hash for each successful operation. The `followup_evidence` ledger leaves the original sample, scores, opinions, case version, ranking and earlier exports untouched. No follow-up data feeds [the frozen study](REVIEW.md).

## Verification

From the repository root with the locked dependencies, PostgreSQL test tools and Chromium installed, run these synthetic checks.

```sh
PYTHONPATH=src .venv/bin/python -m pytest -q --cov=fraud_buster.playbook.followup \
  --cov=fraud_buster.playbook.followup_routes --cov-branch --cov-fail-under=80 \
  tests/unit/playbook/test_followup.py tests/integration/playbook/test_followup_api.py
(cd web && npm test -- run src/features/playbook/Followup.test.tsx src/features/cases/IndependentReview.test.tsx \
  --coverage --coverage.include=src/features/playbook/Followup.tsx --coverage.include=src/features/cases/IndependentReview.tsx)
(cd web && npm run e2e -- e2e/followup.spec.ts)
```

Local verification passed 15 Python tests at 97.34% combined statement and branch coverage. All 13 web tests passed with 100% line and 97.45% branch coverage across the two components. The Chromium test linked a synthetic explanation to an unresolved round, downloaded the separate report and confirmed the original opinions and case version were unchanged. No independent investigator outcomes were measured.
