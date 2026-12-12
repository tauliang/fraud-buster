# Epic 93: auditable anomaly review

Epic 93 extends the existing case service so standalone verified provider/code/window leads can be investigated alongside legacy signal and cluster cases. The [design](../design/EPIC93_REVIEW_WORKFLOW.md) and [implementation plan](../plan/93_REVIEW_WORKFLOW.md) define the scope. Software verification does not establish a genuine human investigation, fraud finding or loss estimate.

## Delivered workflow

- Native provider dossiers pin the publisher revision, exact nine-month R001 arithmetic, original row-group/row/physical coordinates, source-row identities and complete row maps. Admission independently verifies original publisher bytes and cells; extracted reports cannot authorize paths or supply trusted counts. Missing model and peer context stay explicit. Existing signal/cluster contracts and R002/credible-cluster gates are preserved.
- Authorized worklists expose my, unassigned and awaiting-review queues, related links and direct case URLs. Claiming is atomic; reassignment is controlled and priority changes require reasons. Provider/code/end-month filters match one individual signal or provider origin. Cluster-only cases remain in general queues without invented provider/code combinations.
- Typed records requests track question, requested records, owner, due date, responses and draft/requested/received/unavailable/resolved states. Drafting or marking requested sends nothing. Receipt does not resolve a question; unavailability needs a reason and remains a gap. Uploaded/catalog supplements retain source, scope, dates, applicability and unknowns, remain provisional and use authenticated digest-verified downloads. Each supplement is bounded to 10 MiB, with a lower trusted configuration limit permitted.
- Structured assessments separate observed facts, interpretation, alternative explanations, cited evidence, temporal reconciliation, unresolved questions and requested records. Explained, data-defect, unresolved and supported-concern outcomes do not establish criminal or monetary conclusions. Material changes invalidate prior review readiness; scheduling, assignment and priority remain administrative changes.
- Independent first passes bind immutable case material to verified people and preserve both opinions. Provider-origin cases, including mixed-origin cases, require current qualified independent review for readiness. Disagreement requires a third distinct verified adjudicator. Legacy signal/cluster readiness behavior and unused-feature hashes remain unchanged.
- New export jobs freeze authorized case/events, requests, supplements, assessments and the permitted independent-review view. Workers create JSON and readable HTML from that saved basis and publish completion only after both immutable artifacts succeed. Pending first passes remain concealed in that packet even if a later live review discloses them.

## Storage and operator configuration

Use the existing [Python setup](LOCAL_DEVELOPMENT.md), [browser setup](../../web/README.md) and normal checksum-pinned migrations. Epic 93 adds migrations 012–016; do not edit already applied migrations. Prepare a dedicated database/schema before intake. Both commands require pre-applied migrations and never reset or seed the application database; `review-demo` never imports data.

Keep original publisher files, extracted cells, private reports, model artifacts, CAS, operator JSON, secrets, receipts, exports and recordings outside the checkout. Create canonical absolute nonsymlink directories with disjoint raw, build and artifact roots. Runtime root keys are `HHS_DATA_ROOT`, `FRAUD_SCOUT_BUILD_ROOT` and `FRAUD_SCOUT_ARTIFACT_ROOT`; resource keys include `FRAUD_SCOUT_ANALYTICS_MEMORY_LIMIT` and `FRAUD_SCOUT_SPILL_LIMIT`. `provider_source_roots` is a trusted read allowlist. Report-embedded paths and request fields never grant read authority. Preserve final source/CAS logical roots across replay; use trusted read mounts for physical relocation.

The [intake configuration template](../runbooks/SCREENING_INTAKE.md#operator-configuration) is authoritative. Top-level keys are `contract_version`, `settings`, `database_url_file`, optional `schema` and `data_scopes`, `provider_source_roots`, `operator_subject`, `report_dir`, `input_sha256`, `source`, `source_commit`, `feature_manifest_id`, `rule_hash`, `config_hash`, `cohort` and `expected_count`. `source` has `path`, `sha256`, `bytes`, `revision_id` and `population_rows`. The count is fixed at 24. Database credentials are read from a separate mode-0600 file; unknown fields, inline database URLs and caller-provided roles are refused. The default importer has only the primary HCPCS scope. A trusted operator may explicitly configure that required scope plus enrollment/Medicaid/provider and revoked/Medicare/provider in the same cohort; malformed, duplicate or other scopes are rejected. Current whole-case authorization still applies to replay after supplemental evidence. Use a separate replay receipt to preserve the successful runtime health receipt.

The [demo configuration template](../runbooks/REAL_DATA_DEMO.md#operator-configuration) uses `contract_version`, `actual_public_data`, `settings`, `database_url_file`, `cursor_secret_file`, `receipt_path`, `provider_source_roots` and optional `owner_file`, `schema`, `port`, `frontend_root`, `cohort`, `data_scopes`. It requires explicit actual-public-data opt-in and the cohort `hhs-screen-2026-12-11`. It accepts the owned isolated database or a dedicated safe schema, pins every API/worker connection and binds literal `127.0.0.1`; port 8080 is refused. The launcher owns one existing query/export worker. Missing migrations, receipt/case pins, artifacts, current scopes, raw-root access or worker heartbeat makes readiness unavailable.

The primary scope is `hcpcs/Medicaid/billing`; optional separately attached context scopes are `enrollment/Medicaid/provider` and `revoked/Medicare/provider`, all in that exact cohort. Whole-case authorization covers every origin and supplement before worklist counts, filtering, commands or export acceptance. Missing context scope cannot be bypassed by an administrator role.

## Verified people and disclosure

Shared OIDC startup accepts `FRAUD_SCOUT_PERSON_AUTHORITY_FILE`; programmatic composition may provide `services['person_authority']`. Follow the [identity and disclosure guide](../design/INDEPENDENT_REVIEW_AUTHORITY.md) for the complete binding schema. Bindings require trusted namespace/subject, stable opaque person identity, authority/revision, protected attestation reference, verified-human status and a valid bounded interval. OIDC uses the exact configured issuer; local programmatic composition requires server-owned `person_identity_namespace`.

An operator or trusted IdP must actually attest to each human and map aliases to the same person. Different accounts, email addresses or generated IDs do not suffice. The service rechecks both reviewers, alias identity, authority snapshot and expiry at submission, comparison, adjudication and readiness. Submitter and approver must also be different verified people. Missing, revoked, changed or expired authority blocks qualification. Passive expiry does not rewrite old case state or audit events; the protected view and export acceptance report current qualification separately from recorded workflow state.

`case_scope_after_both_v1` conceals every first pass, including the author's saved opinion, until both bound reviewers submit. Ordinary case/events and idempotent acknowledgments contain safe status and opaque IDs. Disclosed opinions retain their frozen material and stale/unqualified labels after later changes. Attestation references remain protected and are absent from HTTP/export binding metadata. Each case retains at most 100 rounds; each round has two immutable first passes and at most 20 adjudications. Overflow fails rather than silently truncating history.

The actual-public-data demo rejects/removes file and service person authorities. Its fixed personas cannot qualify as two verified humans. It reports `data_provenance=actual_public_hhs`, `workflow_mode=demonstration` and `independent_human_review=false`; account switching does not change that limit. Successful agreement/disagreement fixtures use explicit synthetic attestations.

## Frozen export contract

New JSON packets add `machine_manifest` and a verified `summary_artifact` descriptor. The manifest includes each provider dossier's subject/window/scopes, source and selection provenance, rule/calculation, limitations, model/peer context, complete `original_rows`, requests, provisional supplements, assessments and permissible independent reviews. Every original row retains source revision, publisher coordinates, source-row ID, billing/servicing NPI, HCPCS, service month and released lines. The UI preview cap does not truncate this manifest.

HTML escapes source and analyst text, has no scripts/resources/active links, and displays evidence gaps and acceptance-time qualification separately from recorded workflow state. JSON plus HTML share the configured output budget; oversize, corruption or missing artifacts fail explicitly. Both downloads recheck whole-packet/current-scope policy, byte count and digest and audit successful retrieval. The browser independently verifies bytes and SHA-256 before download.

An export's accepted basis and disclosure cutoff are immutable. Workers/downloads do not query live opinions or identities. Disclosed review material has a scrubbed `frozen_material`, a separate opaque `internal_material_hash`, and `public_material_hash_version=1`; recipients can recompute `canonical_id('independent_public_material_v1', frozen_material)`. Old complete JSON-only jobs retain their exact bytes and have no generated HTML summary. Retention conservatively holds summary and protected review references; it does not manage external source, receipt or media retention.

## Interpretation and implementation limits

The source covers historical 2018–2024 service-month aggregates; 2024 is preliminary. A December screening/verification date is not a claim about current billing. Native counts are released lines, with no native beneficiary denominator, service units, payer state or adjudication. Qualified reference evidence and historical eligibility may be unavailable. No imported anomaly, attached document or structured assessment automatically becomes corroboration, a model qualification, fraud probability or loss estimate.

Infinity's original U0003 window precedes the dated action. A separately reproduced later exhibit retains its own dates, scope and provisional status; a New York action cannot establish payer state or improper payment in a national aggregate. T1021 within-cell lines per beneficiary is provisional intensity context, not hours, visits, service units or a sum of unique beneficiaries. Explanations and conflicting/unknown applicability remain recorded for review.

Intake full-hashes the publisher source and independently rebuilds/verifies every admitted dossier. Replay deliberately repeats this work rather than trusting a receipt count. Per-record transactions and principal-bound stable keys preserve existing case work and recover a commit-before-receipt crash as a duplicate. Receipts distinguish accepted, duplicate and failed outcomes in original order. Semantic selection/record identity excludes timing, current Git HEAD and private paths; external execution receipts separately identify implementation HEAD, dirty state and executing importer bytes. Immutable orphan CAS objects after interrupted writes may remain for retention. Health uses bounded artifact checks; admission and material export retain full original-source verification.

## Reproduction

1. Install locked Python/browser dependencies using the linked setup guides. Prepare only the intended isolated database/schema with the normal migration/bootstrap helper described in the demo runbook.
2. Populate the strict intake/demo templates with independently pinned external sources, reports, secrets and final storage roots. Keep one dedicated `operator_subject` and stable roots across retries.
3. Run intake and replay; require 24 accepted/duplicate outcomes, zero failures and no changed case/event history on exact replay. Use a separate replay receipt to preserve the successful runtime health receipt. Retain native receipts outside Git.
4. Build `web/dist`, launch the managed demo, open the configured loopback URL and follow the [browser walkthrough](../runbooks/REAL_DATA_DEMO.md#browser-walkthrough-and-recording). Claim a case, inspect native evidence, draft a request, attach reproduced provisional context and record a `Demonstration:` assessment. Show the blocked human-identity gate and export an unresolved packet.
5. Retain viewport video, narration/transcript, exact code/configuration identities, commands and verified exports in the private demo directory. Exclude sign-in, tokens and developer tools from recordings. Revalidate after material code changes and refresh media as needed.

```sh
fraud-scout import-screen --config /absolute/private/intake.json --receipt /absolute/private/intake-receipt.json
# Repeat the same command for idempotent replay.
fraud-scout review-demo --config /absolute/private/review-demo.json
```

## Verification status

S1–S5 are implemented, independently reviewed and recorded in the plan. S6 actual admission, completed recording and post-investigation replay passed on the frozen implementation. The final full Python suite and separate changed-module audit passed on the frozen source after the scope/history corrections, with zero drift across the 288-file source/config/test manifest. Runtime receipts accurately identify base HEAD `0cb0ed4`, `worktree_dirty=true` and the executing importer digest beginning `86870afb`; the full digest and source/config/test manifest are retained with verification records. These receipts do not claim a clean final commit. Actual receipts, configuration, exports, recording and reproduction assets remain outside Git.

| Check | Recorded result |
|---|---|
| S6 exports, historical privacy, authorization and retention | 136 focused Python tests passed; each of five measured modules exceeds 80% statements and branches (minimum 94.90% statements / 81.82% branches) |
| S6 trusted intake and CLI | Final scope correction: 79 focused Python tests passed; intake 96.77% statements / 87.20% branches, CLI 97.73% / 91.67%; primary-only denial and explicitly authorized replay preserve case history |
| S6 guarded demo factory/routes | Ten focused Python tests passed; demo module 99.44% statements / 92.19% branches |
| Final full Python suite | 1,434 passed, five expected Docker opt-in skips and 136 existing warnings in 587.80 s, exit 0; statements 11,041/11,459 = 96.3522%, branches 3,366/3,980 = 84.5729%, combined 93.3156% |
| Independent final changed-module audit and source identity | All 23 measured modules separately pass >=80% statements and branches; minimum branch coverage is exports at 84.375%; zero source drift across 288 manifest files |
| Final event-history correction | Four real service/HTTP concurrency regressions, including pagination, failed before the fix and passed after it; 285 covering tests passed, service 95.19% statements / 86.36% branches |
| Integrated frontend coverage | 145 tests in 19 files passed; 97.97% statements / 94.61% branches, all unchanged per-file gates passed; no later UI changes |
| TypeScript and production Vite build | Passed; unchanged after backend integration corrections |
| Final real API/PostgreSQL Playwright suite | All ten tests passed in 21.5 s after the history correction, including the complete standalone synthetic-source workflow with explicitly attested fixture people |
| Installed Python dependency compatibility | All 142 installed dependencies compatible |
| Isolated owned runtime migration bootstrap | All 16 checksum-pinned migrations applied and verified |
| Actual source-verified native intake | 24 accepted / zero duplicate / zero failed; all created open, unassigned and unreviewed, with 24 initial events and zero independent-review rounds |
| Actual compiled UI readiness and worklist | Passed; healthy runtime with all 24 cases discoverable |
| Actual investigation packets | Native JSON and HTML digests verified; re-download after a later note returned byte-identical artifacts, with all nine original Infinity rows in the machine manifest |
| Final post-investigation exact replay | Zero accepted / 24 duplicate / zero failed; all 24 case hashes and 42-event history hashes unchanged, with zero rows in all five independent-review tables; separate receipt preserves runtime health |
| Completed actual-data video and supporting assets | 600.000 s, 1600×1000, H.264/AAC 48 kHz mono, ten chapters, approximately 27.8 MB; transcript, offline voice, browser reproduction script and assembly script retained privately |
| Recording quality and evidence limits | First/middle/final frames checked without authentication secrets; audio mean −18.2 dB / maximum −2.4 dB; both leads remain unresolved, with no genuine human review or outreach |
| Independent integration review and scoped correction review | Passed after the single history-race correction; no additional findings or deferred minors in the fix range; formal whole-branch acceptance reviews the committed package before publication |

The five skips are exactly the opt-in tests in `tests/integration/deployment/test_lifecycle.py`: `test_real_jobs_and_down_up_persistence`, `test_worker_interruption_and_process_crash_recover_accepted_jobs`, `test_database_outage_and_migration_failure_are_unavailable`, `test_denied_identity_scopes_and_no_test_controls`, and `test_compiled_browser_journey_on_actual_stack`. They require `FRAUD_SCOUT_COMPOSE_ACCEPTANCE=1`; this full run does not claim fresh Docker lifecycle acceptance.

To reproduce aggregate software checks, set `FRAUD_SCOUT_TEST_DATABASE_URL` to a disposable database (or provide the documented private-cluster prerequisites), then run the normal locked Python coverage command, `npm --prefix web run coverage`, `npm --prefix web run build` and `npm --prefix web run e2e`. The focused browser command is `npm --prefix web run e2e -- e2e/standalone.spec.ts`. Fixtures are synthetic and do not establish human independence. Actual admission, recording and replay use external publisher inputs and the fixed unqualified demonstration profile; no genuine independent human review, fraud/loss or current-billing conclusion is claimed.

Publication uses the single S6 implementation commit, formal whole-branch acceptance review of the committed package before push, and a draft PR from `feat/93` to `main`. The PR records the final committed source identity, validation and private media/receipt outcomes without adding their contents or operator paths to Git.

## Implementation decisions

- Existing browser disposition controls keep their product labels. The earlier ambiguous test selector was corrected to an exact workspace-scoped role in S4; full browser acceptance checks the integrated result. This avoids a product rename made only to satisfy a test.
- S6 exports, intake and demo composition used separate implementation owners with disjoint files, followed by one integration and review gate and one S6 commit. The tradeoff was interface coordination; full software and actual-data acceptance verify the combined behavior.
- Importer replay keeps native whole-case authorization. Explicit, bounded operator reference scopes allow legitimate replay after evidence attachments; leaving scopes absent retains primary-only denial. The tradeoff is that operators must configure the authority their intended review requires.
- Event-history reads hold the shared case row lock in one transaction from current whole-case authorization through selection and full materialization of the bounded page. This prevents a restricted evidence update from committing between authorization and the returned cumulative events, including paginated reads. Sequence/order, public scrubbing and current-scope policy are preserved. The tradeoff is that writers briefly wait while a history page is read, matching the protected-view locking strategy.
