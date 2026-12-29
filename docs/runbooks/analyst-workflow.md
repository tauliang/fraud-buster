# Fraud analyst workflow

For each lead, record what changed, a plausible alternative explanation and the evidence that would resolve the question. Priority measures urgency. Published counts alone cannot establish fraud or loss.

[Practice with fictional data](local-compose.md#follow-a-fictional-lead) · [Reproduce G0463](real-data-demo.md#start) · [Review OIG leads](../automation/oig.md#analyst-walkthrough) · [Watch a two-code investigation](../playbook/demo/Fraud-Intelligence-III.md) · [Review access requirements](../design/INDEPENDENT_REVIEW_AUTHORITY.md)

## 1. Find the work

| Your task | Where to go |
| --- | --- |
| Resume an investigation | In **Cases**, select **Assigned to me** and **Apply case filters**. Open the case title. For a known case, enter **Case ID** and choose **Open case**. |
| Pick up unowned work | Select **Unassigned**, apply filters and check the case history. Enter a **Decision rationale** and choose **Claim case**. |
| Give a case-wide first opinion | As a verified reviewer, open **Cases** → **My first passes** → **Apply case filters**. Open your assignment and choose **First passes**. The item leaves your queue when you submit. |
| Review a readiness request | In **Cases**, choose **Awaiting review** and apply filters. Check the frozen evidence and submitter before deciding. Only a distinct reviewer may approve. |
| Review a specific 97530 line | Open the assigned case link. Use the protected line review, which has separate reviewers, evidence and decisions. |
| Check a new alert | Open **Leads** → **Analytical anomalies**. Confirm the analytical snapshot, rule, provider role, code and window. Choose **Inspect** for a specific window. Check **Related cases** before creating another case. **Back to lead list** returns to that window. |
| Reproduce the five-minute demo | In the [four-file profile](real-data-demo.md), open **Leads** and inspect G0463 through November 2024. Four flagged pairs appear in the queue. The banner also counts four unflagged controls. |
| Check a historical exclusion match | In the [OIG workspace](../automation/oig.md#analyst-walkthrough), choose **OIG** → **All leads**. Use **Source rows** and **Comparisons** for O06, or **Timeline** for O03. Verify identity, dates and the provider’s role before interpreting counts. |
| Examine another type of evidence | Choose **Provider dossiers** for a screened observation or **Clusters** for a network. **Providers** explores relationships. **Link review** records identity decisions. |

**Clear filters** keeps the current queue. For a cluster-only case, clear the provider, code and month filters. If a case is missing, check filters and authorization. If the lead queue is empty, check **Data health** for blocked analyses and missing coverage. The [24-case demonstration](REAL_DATA_DEMO.md#browser-walkthrough-and-recording) opens **All authorized cases**.

Use the short ID below each title to distinguish cases with the same code and dates. Confirm the full ID in the workspace before acting. **Back to worklist** keeps the open case and your unsaved notes in memory. Opening another case, refreshing the page or signing out discards unsaved work.

## 2. Verify and take ownership

1. Inspect the selected time window. Check baseline and scoring months, the denominator, missing observations and source coverage. On a lead, use **Show source preview** and **View contributing rows**. A missing month is unknown. A released line alone cannot establish a visit or a paid unit.
2. Reuse an existing case when it covers the same question. Otherwise choose **Create case with this signal**, **Create provider case** or **Create cluster case** at the source. Confirm the case owner and version. The case keeps its pinned evidence when the analytical snapshot changes.
3. As the assigned analyst or reviewer, use **Enter rationale** to provide a fresh **Decision rationale** before each case action. It clears after a successful save. Private opinions and 97530 decisions use their own fields. For an open case that warrants investigation, choose **Triage case**, then **Start review**. For a handoff, record the open question, next evidence, owner and due date before choosing **Assign case**. Confirm the new assignee can access every attached source. An administrator can manage assignment and priority without acquiring review authority.

On the case page, **Next step** reflects your role and the case state. The section buttons take you to **Pinned evidence**, **Requests**, **Notes**, **Decision**, **History** and **Exports** without changing the case link. Provider cases add **Assessment** and **First passes**. On a 97530 case, use **97530 investigation steps** for the two questions, lines and follow-up.

## 3. Record facts and test explanations

Use **Review note** for observations and **Interpretation** for competing explanations. Save with **Save review note**. Keep patient details, raw clinical text and credentials out of notes. Correct an earlier entry by referencing its event sequence in **Audit history**.

| Case | What to check before advancing |
| --- | --- |
| Signal | Compare the trigger with the original rows. Document plausible reporting, unit or caseload changes and the records needed to test them. |
| Provider dossier | In **Investigation assessments**, cite evidence, test alternatives and list outstanding questions. Choose **Record provider assessment**. Read the recorded outcome and gaps before selecting a disposition. |
| Cluster | Use [Network checks](../intelligence/CONNECTIONS.md) to inspect coverage, source evidence, membership changes and the largest hub. Record each member separately under **Member evidence review**. A supported concern needs independent evidence for that member. The second reviewer records a separate assessment. |
| 97530 deep dive | Open **Related codes** when available. [Compare and link](../intelligence/WORKSPACE.md) the discovered code on the existing case. Track servicing IDs and billing volume separately under **Two questions to resolve**. Use **Restricted evidence** for approved receipts. A mapping correction can restore IDs while service volume remains unresolved. |

### Track a records request

1. Under **Tracked evidence requests**, enter the question, records, owner and due date. Choose **Save request draft**. The free-text **Evidence request** in review notes has no status.
2. Select **requested** only after authorized outreach. Use **Update request** to save a change. Attach a supplemental response and link it before recording **received**.
3. Record why the response resolves the question or why records are unavailable. To reopen a resolved request, select **requested** and explain why.

The [deep-dive registry](../deep-dive/REGISTRY.md) has separate access and receipt controls. None of these actions sends a request.

## 4. Route the right review

In the G0463 walkthrough, the simulated reviewer checks whether the case is ready for follow-up. That approval leaves the underlying question open. A qualified independent review requires distinct verified people.

- **Provider cases.** Under **Independent first-pass review**, the assignee names two distinct [verified people](../design/INDEPENDENT_REVIEW_AUTHORITY.md). Choose **Start fresh independent round**. Each reviewer cites evidence, enters active time when required and chooses **Submit concealed first pass**. Both opinions become visible together. A disagreement needs a third verified adjudicator. Agreement on an unresolved finding leaves readiness blocked. Switching demo accounts cannot qualify a round.
- **97530 examined lines.** The separate [line review](../deep-dive/REVIEWS.md) names two reviewers and a distinct adjudicator. Record a supported decision for each question. If a verified identity changes while evidence stays the same, an unblinded assignee can [restart the stale line review](../deep-dive/REVIEWS.md#restart-a-stale-line-review). Both reviewers must submit fresh opinions. Recheck any service or billing-error decision on volume after replacing a disclosed round. If records are missing, leave the investigation open and prepare an [unsent draft](../intelligence/BRIEF.md). Line review and case-wide review serve different purposes.
- **Readiness.** The assignee enters a **Readiness conclusion** and chooses **Request second review**. The case stays in review. A distinct reviewer checks the frozen evidence and rationale before choosing **Approve readiness**. If support is insufficient, withhold approval and identify the gap for the assignee. Material changes invalidate approval. Recheck the current evidence before resubmitting.

### Prepare a handoff

Before you change the assignee, save a short note with the case ID and version you reviewed, the finding and its source, the strongest alternative explanation, outstanding request IDs, the next owner and the next review date. Record any access constraints. Give the recipient the case link through an approved channel. They should confirm the full case ID and current version before acting. Keep sealed opinions out of handoff notes.

## 5. Preserve the decision and follow up

For a case packet, use **Frozen exports** → **Request pinned export** → **Refresh export**. Verify the case version before downloading. For a deep-dive recommendation, use **Save recommendation** → **Create draft export**. The [leadership summary and restricted record](../deep-dive/REPORTS.md) have different audiences. Keep downloads in approved storage outside Git.

To close, select a **Disposition**, explain the evidence in **Decision rationale** and choose **Close case**. A duplicate needs a different authorized case ID. A 97530 investigation needs current verification and both questions explained or traced to a data defect. A no-issue disposition requires both to be explained. Approval, export and a referred disposition never transmit a referral or change a payment.

If evidence changes, use **Return to review** on an approved case or **Reopen case** on a closed one. Reassess affected decisions. [Day 90 and day 180](../playbook/FOLLOWUP.md) run from disclosure of the first opinions. Later evidence stays out of earlier checkpoints.

### Recover from a conflict

- If another person saved a change, choose **Load latest case** and compare **Audit history** with your draft. **Reapply review note** resubmits the original note. To revise it or reconsider another action, choose **Cancel stale command**, then enter a fresh reason and save against the current version.
- If you lose the response to a save, **Retry original command** repeats the same request with its original identifier. Check the case version and history before creating another command.
- If a private review changes while you work, use **Load latest review basis**. Reapply only if the assignment and evidence still match. Otherwise discard the private draft and review the new assignment.

## Work from the investigation packet

1. In **Cases**, check the task inbox first. A handoff requires acknowledgement. If the case conflicts with your duties, decline with a reason. Missing access goes to a supervisor. A task does not grant access.
2. Open **Investigation packet** on a prepared case. Compare the release date, window and grouped alerts. Use **Separate alert** on a mistaken automatic link while the case is still open. Explain the correction. The original event remains in history.
3. Separate the identifier question from the volume question. Expand a proposed explanation and follow its exhibit links. Missing data never establish a negative result. In **Related investigations**, check the supporting pins before confirming or dismissing a relationship. Correct a mistake with a new rationale.
4. Resolve record gaps through the named custodian. Saving an internal draft does not send it. For a possible repeat, check the effective payer, code, replacement sequence, encounter and payer evidence before recording a decision. Never treat public line counts as an amount.
5. Review **Case checks** and the **Draft investigation brief**. Open the cited evidence, select a supported next step or reject the draft. Case handoff and final disposition are separate actions. Prepared conclusions are withheld during a sealed first pass. A stale or missing packet requires a fresh scheduled run. Check the case version after any concurrent change.
6. A correction can change one question while the other remains valid. Review the dependency and affected evidence in the task before acknowledging it. A closed case stays closed until an authorized person explicitly reopens it.

[Watch the historical and synthetic examples](../automation/demo/README.md) or [review the operator guide](../automation/surveillance.md).
