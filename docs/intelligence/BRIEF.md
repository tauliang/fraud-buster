# Review a two-code evidence brief

An authorized assignee can [link a comparison](WORKSPACE.md), record each request owner and next review date under **Restricted evidence**, then read **Evidence by code** and **Unsent draft**. Save the human recommendation and choose **Create draft export**. This uses the existing [review rules](../deep-dive/REPORTS.md). Neither generating a draft nor changing a tracker status contacts a custodian.

The [CMS case brief](https://www.cms.gov/files/document/state-medicaid-fraud-war-room-case-presentation-brief.pdf) and [data request](https://www.cms.gov/files/document/state-medicaid-fraud-war-room-data-request-form.pdf) inform the questions. This is an internal preparation record. It cannot substitute for approval, a secure exchange, an official submission or a payment determination.

## Field guide

| Investigator question | Restricted source | Leadership projection |
| --- | --- | --- |
| What changed? | Source release, pinned comparison edition, per-month digests, series and scoring rule version | Two code totals and counts missing IDs for December 2022 through February 2023 |
| How unusual was it? | The comparison records eligibility, exclusions, index inclusion, completeness and the rule | Complete and incomplete controls, eligible billers and simultaneous growth where disclosure permits |
| Who provided services? | Provider timeline and dated registry references. The network field counts missing or invalid servicing IDs. | Provider coverage status and the network limitation |
| What changed in the reporting chain? | Received [audit editions](PAIRED_REVIEW.md), aligned handoffs and corrections, coded by source version | Per-code ID status, no record handles |
| Which services were supported? | Corrected payer histories, checks on units and any review disputes, cited by edition | Separate volume result per code. A discrepancy needs review. |
| What evidence is missing? | Tasks, responsible owner, custodian if known, legal basis in the request tracker, next review date, conflicting evidence and unanswered questions | Outstanding request count and unsent status |
| What changed since review? | Snapshot digest, case revision timeline, earlier exports, superseded audit versions and independent review disclosures | Source classification, renewed review indicator and conflicts |

Only the unblinded, currently assigned analyst may retrieve an export. Reassignment, missing approvals or revoked source scope block access. Corrected records create new editions. They retire the active review and require a new recommendation. Existing exports remain frozen. The restricted record includes internal notes and evidence handles. Keep it within the approved environment. The separate typed leadership projection excludes those fields, free text, identifiers, dates of individual services and row addresses.

## Evidence checklist

- [ ] Recheck the source and two monthly series under the pinned rule. Examine incomplete histories and the selected comparison population.
- [ ] Ask the responsible custodian to confirm state, payer, scope, authority and return channel. Leave missing values unknown.
- [ ] Compare submission, conversion and published fields around December 2022 and August 2023. Account for rejected rows and later corrections.
- [ ] Check linked adjudications, units, payments, authorizations, schedules and clinical records. Review legitimate growth, split lines and substitutions.
- [ ] Record conflicting evidence. Require independent opinions before relying on examined amounts. A change to ID reporting cannot establish service support.
- [ ] Verify ownership, review dates and approval outside the draft. The tool sends nothing.

## Reproduce the masked example

Run the [disposable recording server](../deep-dive/RECORDING.md) with the protected historical release and archive. From the 97530 lead link the discovered code, set both request due dates, choose **Seek records** for **Both questions** and save the draft export. Read the summary only. The 97530 total is 2,439 lines with 2,439 missing IDs. The 97110 total is 2,924 with 2,876 missing. All 30 other complete codes retained their IDs, with 77 incomplete histories. The exploratory comparison has one joint growth result among 2,291 eligible billers. Provider history is unavailable, network coverage is incomplete, and both volume questions remain unresolved.

For training, run fresh servers with the split and exception scenarios and receive **Audit · v1** on the billing volume request in each. The first simulation restores IDs with no line change. The second flags one possible repeated payment for review after correction. Keep each database, export and decision separate. Run the [integration tests](../../tests/integration/deep_dive/test_comparison.py) to exercise blinded votes, tampering, corrections and withdrawal of access.
