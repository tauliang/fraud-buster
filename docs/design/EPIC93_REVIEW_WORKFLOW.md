## Goal

Let an authorized investigator take a reproducible standalone anomaly from screening through evidence collection, explanation checks, independent review and a documented disposition in Fraud Scout. The December 12 anomaly report should become a usable review workload in the application, rather than a separate document whose follow-up must be managed elsewhere.

Extend the existing case system. This epic delivers review capabilities; it does not establish fraud, obtain restricted records, complete a population campaign or promote a model.

## What exists and what is missing

Audit baseline: `main` at `60b277a6b057afc7e1d3506e06282cbfba958b92`, checked December 12, 2026. Its file tree matches the locally inspected implementation. Existing issues and actual code were inspected; tests were not rerun for this planning task.

| Capability | Already implemented | Extension needed |
| --- | --- | --- |
| Case lifecycle | Assignment, triage, review, close/reopen, dispositions, corrections, expected-version checks and idempotent commands | Reuse these commands; add case work priority and a reason for changing it |
| Case discovery | Read a case by its UUID; browse published signals and clusters | Authorized, paginated worklists; links between leads and actual related cases; review-state, assignee, priority and disposition filters |
| Intake | Create cases from published signal IDs or published cluster snapshots, with pinned evidence | Explicit standalone provider/window dossier origin; ingest qualified screening output without fabricating signals or clusters |
| Evidence | Immutable analytical bundles, original-row references, notes and pinned JSON exports | Scoped supplemental documents/exhibits; tracked records requests, responses and unavailable-evidence outcomes |
| Review reasoning | General factual/interpretation notes; structured mechanism, benign checks and member assessments for clusters | Structured reasoning, alternative explanations and program/state/date reconciliation for standalone leads |
| Independent review | Distinct-reviewer approval for external readiness; authenticated cluster-member assessments | Standalone first-pass assessments, protected independence, disagreement resolution and reassessment tied to the exact evidence basis |
| Audit and exports | Append-only authenticated events, authorization, readiness invalidation, immutable historical exports and integrity checks | Extend the existing machinery to cover the new origins, requests, evidence and assessments |

Implementation references:

- [Case commands and readiness](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/src/fraud_scout/cases/commands.py), [case service](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/src/fraud_scout/cases/service.py), and [case API](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/src/fraud_scout/api/case_routes.py).
- [Case workspace](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/web/src/features/cases/CaseWorkspace.tsx), [lead queue](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/web/src/features/leads/LeadQueue.tsx), and [cluster-member review](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/web/src/features/clusters/MemberReview.tsx).
- [Current review design](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/docs/architecture/DETECTION_AND_REVIEW.md) and [previous gap-closure plan, iterations 7 and 9](https://github.com/tauliang/fraud-scout/blob/60b277a6b057afc7e1d3506e06282cbfba958b92/docs/plan/tryharder/GAP_CLOSURE.md). Those two proposed iterations are design inputs, not evidence that standalone intake and independent review are already implemented.

## Intended workflow

`Verified standalone dossier → unreviewed case → assigned triage → investigation and evidence requests → independent assessments → resolved or explicitly unresolved disposition → frozen export`

Review state, analyst disposition, reference qualification and any finding of wrongdoing remain separate. Analysts can close an explained pattern, record a data defect, retain insufficient evidence or recommend further investigation. An unresolved lead must not be counted as benign, a completed independent review or confirmed fraud.

Reference scenarios from the December 11 screen, both still unreviewed:

- **Infinity Diagnostics Laboratory, NPI 1851726731:** 256,385 released claim lines in November 2022–May 2023, after the October 31, 2022 action date on the [New York Medicaid exclusion list](https://apps.omig.ny.gov/exclusions/ex_formatted_list.aspx). The national activity is not allocated to New York and does not establish improper payment; the provider has previously been flagged publicly.
- **NPI 1881061695, T1021:** March–May 2022 counts of 85,687 / 99,371 / 95,899 versus a six-month median of 13,921.5; the minimum ratio is about 6.16. None of 87 complete-history same-code peers exceeded four times baseline. Provider-specific reporting and service-unit explanations remain unresolved.

## Implementation breakdown

The work packages below are the proposed story boundaries. They are part of this epic; separate child tickets have not yet been created.

### S1. Import and pin standalone provider dossiers

**Depends on:** existing case, artifact, source-lineage and authorization contracts.

- Define a versioned standalone origin with provider NPI and role, program/service scope, observation window, hypothesis, source revision hashes and publisher row locators, rule/configuration/commit identities, exact calculations, coverage and limitations. Include model and peer-context identities only when available and supported.
- Produce and verify a native immutable dossier from the existing qualified screening evidence. A Word report or CSV is a summary; it is not sufficient proof without the underlying manifests and source calculations.
- Create or attach the dossier through the existing case service and analyst application. Preserve source identity and review history when later analyses add related observations. Do not merge cases solely because an NPI matches.
- Make imports idempotent and disclose duplicates and rejected records. Never fabricate a published signal/community ID, claim a partial campaign is complete or relax cluster publication gates to import an individual lead.

**Acceptance:** An isolated provider with no graph and no supported model score can enter as an unreviewed standalone case when its source evidence verifies. A tampered count, locator, digest or scope fails explicitly. Repeating the same import creates no duplicate case or event.

### S2. Make the review workload discoverable

**Depends on:** S1; existing assignment and event commands.

- Add a bounded case-list API and UI with “assigned to me,” unassigned and awaiting-review views. Support state, assignee, priority, disposition and provider/code/window filtering with stable pagination.
- Define authorized creation of an unassigned case, atomic claim and reassignment authority as new behavior: the current service defaults to a concrete assignee and allows only that assignee to assign. Concurrent claims must leave exactly one owner; extra assignment powers require an explicit server-side role policy.
- Show actual related cases on leads and dossiers; replace the lead queue’s “Related case count: Not evaluated” placeholder with authorized results. Provide direct case links so analysts do not need to copy UUIDs.
- Add audited case priority and rationale while keeping analytical scores unchanged. Do not expose another user’s unauthorized case through results, counts or filters.

**Acceptance:** An analyst can find, assign, prioritize and reopen an imported lead from the worklist. Filters, counts and case links respect scope; concurrent edits retain the existing stale-version and retry behavior.

### S3. Track evidence requests and supplemental exhibits

**Depends on:** S1; existing artifact storage and access controls.

- Replace evidence-request-only prose with structured requests: question, requested records, owner, dates, status, linked responses and an append-only history. Distinguish draft, requested, received, unavailable and resolved; receiving a file does not automatically resolve the question.
- Attach authorized documents and analytical exhibits through a typed, integrity-checked contract. Retain source/publisher, retrieval and first-known dates, effective interval, applicable identity/role/program/state/service scope, digest and provenance. Preserve missing and conflicting fields explicitly.
- Pin R002/status and peer-comparison exhibits as supplemental context without asserting they satisfy the existing R002 activation or independent-corroboration gates.
- Keep newly attached references provisional until their separate qualification contracts pass. File integrity and attachment do not qualify an assertion as corroboration or activate a detector.
- Enforce bounded input sizes and approved storage roots, retention and download authorization. Keep raw data, private paths, secrets and restricted records out of Git and issue bodies. Prepare records requests without automatically sending them or contacting providers.

**Acceptance:** A request can be fulfilled by linked evidence or marked unavailable with a reason. Both states remain auditable. Unauthorized, corrupt, missing, oversized and out-of-scope evidence fails safely; unavailable records remain an evidence gap.

### S4. Record the investigation’s reasoning and reconciliation

**Depends on:** S1 and S3.

- Add a structured standalone assessment: specific suspected mechanism, observed facts, investigator interpretation, alternative explanations checked, result and rationale, supporting evidence, unresolved questions and records needed.
- Reuse existing temporal/reference logic for identity, role, program, state, service period, action date, publication/known date, boundary months, reinstatement and conflicting history. Do not infer the payer state from an address or enrollment segment.
- Record whether a pattern is explained, a data defect, unresolved or a supported concern using explicit assessment semantics mapped to the existing case dispositions. Preserve established historical cases and prior public flags separately from novel discovery.
- Display source-cell line counts and within-cell beneficiary ratios with their actual units. Model ranks remain anomaly scores; unsupported models remain neutral. Keep monetary conclusions disabled unless their separate qualification is satisfied.

**Acceptance:** Infinity-like activity after a New York action remains unresolved when the paying state and adjudication are missing. A T1021-like growth/peer pattern records reporting and service-unit alternatives without becoming a fraud verdict. A documented contractor transition can explain or downgrade a lead with a cited reason.

### S5. Support independent review and disagreement resolution

**Depends on:** S4 and the existing authentication, assignment and readiness contracts.

- Bind first-pass assessments to the exact dossier, selection, material evidence and case version. Use server-derived identities and verified person independence; two accounts or two automated opinions do not establish two independent reviewers.
- Define the trusted operator or identity-provider person-identity/attestation contract. Distinct authenticated subjects alone establish different accounts; missing or unverifiable independence evidence must leave independent-review completion blocked or unqualified.
- Protect pending first-pass decisions in API responses, event history and exports, as well as the UI. Reveal them when the declared review protocol permits comparison.
- Preserve both assessments, disagreements and any adjudicator’s resolution with evidence and rationale. Allow an unresolved disagreement to remain unresolved rather than inventing consensus.
- Invalidate stale approvals and completed-review attestations after material evidence, scope or assessment changes. Reuse reopen and external-readiness commands; distinguish readiness approval from adjudication and from an external referral.

**Acceptance:** Same-person/self-approval, unauthorized access and stale-basis submissions are rejected. Two independently authenticated reviewers can agree or disagree on a pinned standalone dossier; resolution and later reassessment retain the original decisions. Actual reviewer availability is reported separately from software completion.

### S6. Extend exports and prove the complete workflow

**Depends on:** S2–S5. Add focused tests alongside each package rather than postponing them to S6.

- Extend current audit events, basis hashing, retention and frozen exports for standalone origins, requests, supplements, explanation checks, reconciliation, assessments and disagreements. Preserve legacy signal/cluster case and export compatibility.
- Export a readable review summary plus a machine-readable evidence manifest. Include source/row identities, hashes, exact numbers, qualifications, outstanding requests and reviewer decisions at the exported version. Respect first-pass concealment and whole-packet authorization.
- Add backend/API, migration and browser regressions for the complete import → worklist → assign → evidence → assessment → independent review → disposition/reopen → export path. Cover idempotency, concurrency, tampering, unavailable evidence, reassessment and old exports after a rescore or case edit.
- Update the README and reviewer runbook with setup, supported origins, permissions, draft request handling, interpretation limits and reproduction instructions.

**Acceptance:** Existing historical exports still verify after later edits. The new end-to-end path works locally; relevant suites pass, and new or materially changed review modules achieve at least 80% statement and branch coverage. Fixtures are clearly distinguished from actual independent investigations.

## Epic acceptance criteria

- [ ] The existing 24 source-reconciled provider/code patterns can be ingested as a review workload with explicit per-record outcomes and no silent omissions. Invalid or unavailable evidence remains an actionable failure; it cannot become a successful reviewed case.
- [ ] Every accepted dossier begins unreviewed, retains exact source/provenance and coverage, and can be found, assigned and followed through the workflow without a completed graph campaign or a manufactured model score.
- [ ] The Infinity and T1021 scenarios above have source-backed review screens, structured reconciliation, explanation checks and linked evidence requests. Their current uncertainty remains visible.
- [ ] Analysts can record explained patterns, data defects, insufficient evidence and supported concerns with evidence and rationale; transitions and adjudication do not automatically assert criminal conduct or losses.
- [ ] Independent decisions, concealed pending reviews, disagreements, corrections, reopening and material-change invalidation work through authenticated server-side controls.
- [ ] Requests, supplements, reasoning and reviews are retained in immutable history and authorized, reproducible exports; legacy cases still behave as before.
- [ ] Local backend/browser checks, migration compatibility and the coverage requirements above pass, with commands and results recorded. Planning, fixtures and software completion are not reported as live investigative outcomes.
- [ ] No raw/derived datasets or private reports are uploaded to Git, no restricted evidence is assumed obtained, and no records request or referral is sent automatically.

## Relationships and completion boundary

- Reuse the shipped foundations from #28–#33 and #87–#88; do not reopen completed foundation stories or rebuild their case, audit or export services.
- Supports #77 and #89 by making standalone findings reviewable. It does **not** satisfy their corroborated potential-fraud or credible-cluster acceptance merely by creating cases or collecting analyst opinions.
- Supports the genuine investigator-evaluation work in #45 and parent #43. Benchmark qualification, complete-search accounting, model promotion and actual independent reviewers remain separate prerequisites for those outcomes.
- The six work packages depend on one another as specified above; there is no dependency on resolving #77/#89 or finishing unrelated graph scopes before workflow implementation can begin.

Completion means the review workflow is implemented and verified. Finding fraud, receiving external records, qualifying all historical references and completing the broader pilot are separately evidenced outcomes.
