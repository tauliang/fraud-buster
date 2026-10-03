# API and case-service contracts

## Common protocol

Use `/v1`, JSON UTF-8, UTC RFC3339 timestamps, ISO calendar dates, string identifiers and decimal strings for monetary metrics. Reject unrecognized write fields. Every response includes a request ID; analytical responses additionally identify snapshot and contract versions. Unknown values use null plus a reason/status, never an empty string standing for zero.

Errors use a stable envelope: `code`, safe `message`, `request_id`, optional field `details`, and `retryable`. Use 400 invalid input, 401 unauthenticated, 403 unauthorized scope/action, 404 unavailable entity, 409 state/idempotency conflict, 412 stale case version, 422 unsupported cohort/capability request, 429 bounded service capacity and 503 temporary dependency failure. Do not return SQL, credentials or unrestricted filesystem paths.

Shared deployments validate identity through a configured OIDC issuer/audience and map verified claims to application roles/scopes. A local pilot can use an explicitly configured loopback-only development identity, disabled by default in shared deployment. Actor IDs come from authentication, never a request body.

## Read operations

| Endpoint | Inputs | Response contract |
|---|---|---|
| `GET /datasets` | Optional dataset ID | Registered revisions, integrity, source dates, coverage, manifest link |
| `GET /snapshots/{id}/quality` | Authorized snapshot | Checks, capability states, denominator/exclusion metrics and issue records |
| `GET /signals` | Required snapshot; optional rule/subject/queue; limit 1–100 | Signal summaries, priority factors, evidence status, next cursor |
| `GET /signals/{id}` | Signal ID | Full trigger, scope, quality, evidence manifest and review guidance |
| `GET /providers/{npi}/history` | Required snapshot, role, dataset, bounded month range | Qualified monthly mart, missing-month statuses, coverage and reference context |
| `GET /analysis-runs/{id}` | Run ID | Request, execution stage, evaluation outcomes, output snapshot, safe failure reason |
| `GET /cases/{id}` | Case ID | State, assignee, disposition, attached pinned signals, event sequence, version |
| `GET /cases/{id}/events` | After sequence; bounded limit | Ordered immutable review events |
| `GET /query-jobs/{id}` | Job ID | State, result manifest, truncation/limits or failure |

Resolve an active snapshot once if a convenience endpoint is added; return its ID. Never silently switch snapshot while paging. Cursors bind snapshot, canonical filters, sort version and last sort tuple; sign them and reject changed filters. Default sort is fixed for the selected queue with signal ID as a deterministic tie-breaker. Cases have their own versioned sort and are not immutable; document that concurrent edits may move them between pages.

## Asynchronous requests

`POST /analysis-runs` requires an `Idempotency-Key` and body fields `revision_ids`, `reference_ids`, `rules` with config hashes, `cohort`, and optional requested partitions. Resolve all versions at acceptance. Validate authorization and prerequisites before recording a request. Return 202 with request/run ID and a Location header. If downstream reference interpretation is blocked, return explicit accepted-but-blocked evaluation status rather than a clean result.

Idempotency scope is principal + endpoint + key. Store canonical body hash and response identity in the same transaction as request/outbox creation. A repeat with the same body returns the original request; the same key with a different body returns 409. Retain keys at least as long as the referenced request. Concurrent unique-key collisions resolve through the database, not an in-memory cache.

`POST /query-jobs` accepts only a registered template ID, snapshot and schema-validated parameters. Initial templates: provider history detail, contributing-cell extraction and bounded relationship neighborhood. No arbitrary SQL. Set pilot bounds of 60 seconds execution, 10,000 result rows and 100 MiB output, configured by template; exceedance returns explicit partial/truncated or failed status according to that template. Scan budgets may be lower than output limits. Authorization applies before execution and again to result retrieval.

Cancellation is a separate authenticated operation. Pending jobs can cancel immediately; running workers acknowledge cancellation at safe boundaries. Published results remain immutable. Browser disconnection does not cancel a durable job.

## Case commands

`POST /cases` requires idempotency, at least one authorized published signal, optional assignee and title. It creates version 1, attaches signals and appends a creation event atomically. Signals may appear in multiple cases; the UI warns about related cases rather than silently merging investigations.

`POST /cases/{id}/events` accepts a typed command with `expected_version`, client command ID and reason/evidence references. Command types are add_note, assign, attach_signal, triage, start_review, close, request_external_readiness, approve_readiness, return_to_review and reopen. Deduplicate command ID within a case and compare its body hash. Duplicate retries return the original event without repeating the mutation.

Lock the case row in a transaction, authorize the command, compare version, validate transition and evidence, append event, update materialized case state/version, then commit. Notes and attachments also increment version. Events cannot be edited; corrections append a new event referencing the corrected event.

| Transition | Required conditions |
|---|---|
| open → triaged | Assigned analyst accepts review; reason recorded |
| open → closed | Disposition and explanation, including duplicate-case reference when applicable |
| triaged → in_review | Assigned analyst starts |
| in_review → closed | Disposition, rationale and supporting evidence references |
| in_review → ready_for_external_review | Frozen case basis, submitter request and distinct authorized reviewer approval |
| ready_for_external_review → in_review | More evidence requested or material basis changed |
| ready_for_external_review → closed | Final disposition and explanation |
| closed → in_review | Authorized reopen command with reason; previous disposition retained in history |

Readiness approval binds a hash of attached signals, evidence, material assertions and requested conclusion. Material edits invalidate approval and return readiness to in_review; routine assignment changes do not alter the evidence basis but remain audited. A reviewer must be distinct from the submitting analyst even when one person holds both roles. Readiness never dispatches a message.

`POST /cases/{id}/exports` pins expected case version and event sequence, validates access and returns 202. Build the export from that immutable basis; a later note does not change the package. Every download is authorized/audited. Avoid permanent public URLs; shared deployments use short-lived access links with documented expiry.

## Permissions

| Action | Analyst | Reviewer | Administrator |
|---|---|---|---|
| Read authorized data/signals | Yes | Yes | Only with data scope |
| Create/review assigned case | Yes | Yes if assigned | No implicit review authority |
| Approve external readiness | No | Yes, distinct from submitter | Only with reviewer role |
| Manage source/policy versions | No | Review policy evidence | Yes, with recorded approval basis |
| Manage access and execution | No | No | Yes |

All roles still need dataset/cohort scope. Privileged management does not bypass evidence contracts. Enforce ownership/assignment changes and reviewer authority on the server, not merely disabled buttons.

## Iteration 09 authentication and read implementation

The application receives validated runtime settings, a catalog service and a secret of at least 32 bytes for HMAC-SHA256 pagination. Shared identity tokens use RS256 with required `iss`, `aud`, `exp`, `iat` and `sub`; the configured HTTPS JWKS resolver has a bounded cache and network timeout. Verified `roles` and `data_scopes` claims must be issued by the trusted identity authority. Scope entries explicitly bind `dataset`, `program`, `provider_role` and `cohort`; administrator role alone grants no data access. Configure that claim mapping at the identity provider before shared deployment. A key resolver may be supplied by the deployment composition root, never by an HTTP request.

Signal queues use immutable per-snapshot priority ranks with signal IDs as tie-breakers. Cursors bind `snapshot`, canonical `rule`/`subject`/`queue` filters and `priority-v1`. Monthly history accepts an inclusive range of at most 120 months and returns missing months as null with `missing_or_suppressed`, while amount fields remain null/unqualified. Internal artifact URIs and roots are excluded from public responses.

### Durable requests and bounded templates

`accept_request` consumes a resolved application envelope with internal endpoint `analysis` or `query`; HTTP routes supply that field and reject it in browser bodies. Query requests carry `template_id`, `snapshot_id` and `parameters`. Analysis requests carry pinned `revision_ids`, `reference_ids`, rule/config hashes, `cohort` and optional month `partitions`. Logical scope keys resolve through the reviewed publisher dataset IDs. Configuration values, implementation versions and source provenance are pinned at acceptance; no worker resolves a mutable latest version.

Request/outbox/query records are created in one PostgreSQL transaction. Idempotency scopes principal, endpoint and key; accepted bodies and original responses are immutable. The JSON `request_id` on job responses identifies the durable request and remains stable on retry; `X-Request-ID` identifies the individual HTTP exchange. Query result/status reads require owner or execution-administrator access plus the original data scope. Administrator role alone cannot bypass scope.

Dispatcher leases use tokens and expiry. A deterministic Dagster run ID derived from the outbox run key prevents duplicate effective runs after lost acknowledgments; a changed pinned input hash is a terminal integrity failure. The deployment supplies the private job, pinned configuration resolver and submitter using a persistent Dagster instance. The request enters dispatched/dispatching before external submission, so cancellation during submission becomes a visible cancellation request for safe worker acknowledgment. Unqualified reference interpretation is accepted as blocked and is not dispatched.

Templates `provider_history_detail`, `contributing_cells` and `relationship_neighborhood` use schema-validated parameters and static bound SQL. Relationship context is one-hop qualified billing-to-servicing count aggregation from the same HCPCS snapshot, without inferred identity linkage. The current version is `count-query-v1`. Upper operator ceilings are 60 seconds, 10,000 rows and 100 MiB output; a lower 100 MiB source-artifact scan budget, four threads, 256 MiB memory and 256 MiB spill apply to the local pilot. Result row/byte limits return explicit partial/truncated status; timeout/input-integrity failures return failed with null rows and no result. Query outputs are closed, hashed immutable JSONL artifacts before their catalog transaction commits. Lease fencing and a final cancellation check prevent a stale worker or cancelled job from publishing a result.

### HTTP ownership and cancellation recovery

Each HTTP operation acquires and closes an exclusive PostgreSQL connection in autocommit mode; repositories own their explicit atomic transactions and commit before acknowledgment. A deployment may supply `connection_factory`; it must return a fresh, idle connection. The injected `connection` fallback is only a configuration prototype: request connections clone its DSN/search path, never its caller-owned transaction. Catalog services bind to the acquired request connection. Direct domain calls still honor deliberate outer transactions.

Dataset metadata checks source provenance against all four scope dimensions. Missing program, role or cohort metadata grants no access. A scoped dataset filter whose stored revisions are unauthorized returns 403; a broad listing contains only authorized revisions. Source `role` maps to the authorization claim's `provider_role`.

Synchronous monthly history uses the same static-query executor and scan/time/memory/thread/spill bounds as durable query jobs. Oversized inputs are rejected before whole-file hashing. A bounded history response that would truncate fails with a named capacity outcome rather than inventing missing months.

Cancelling a dispatched analysis request retains its outbox until the deterministic external run is known absent, stopped or terminal. The Dagster adapter checks the input hash and durable run state; an in-flight cancellation remains `cancelling` until acknowledged. The deployment can provide a cancel callback for its private runner. Cancel acknowledgments and operational request/outbox state changes are fenced and atomic. Dispatch transport failures are visible in the request's safe error/stage fields.

## Iteration 10 command contract

Case creation accepts `signal_ids` (1–32 distinct published signal IDs), optional `assignee` and `title`, with an `Idempotency-Key`. The assignee defaults to the authenticated subject. Existing case reads require every pinned dataset/program/provider-role/cohort scope; edits additionally require an analyst/reviewer role and the assigned subject. Scoped reviewers may approve a readiness request without being its assignee. Administrators have no implicit review authority. An assignee string designates responsibility; it grants no data scope or role.

Commands use `command_id`, `type`, `expected_version`, nonempty `reason`, `evidence_refs` (attached evidence bundle IDs) and strictly typed `parameters`. Parameters are `{note, corrects_sequence?}` for add_note, `{assignee}` for assign, `{signal_id}` for attach_signal, `{disposition, duplicate_case_id?}` for close, `{conclusion}` for request_external_readiness and `{basis_hash}` for approve_readiness; remaining types require an empty object. Dispositions are no_issue, duplicate, insufficient_evidence, further_review and referred. Duplicate disposition requires a distinct authorized case. Referred records a human decision only.

Every note is a material assertion, including an appended correction. Readiness hashes include pinned signals and manifests, notes, selected supporting evidence and requested conclusion. Notes/attachments clear a pending request or approved basis; approved readiness returns to in_review. Assignment preserves that basis. Events store the historical resulting state and cannot be updated/deleted. Command retries require the original authenticated actor and current data scope, return the original event state even after reassignment, and reject changed bodies. Edit authority is checked before stale versions.

### Frozen exports

`POST /cases/{id}/exports` accepts only `{expected_version}` and returns a durable `job_id` with `Location: /v1/exports/{job_id}`. The unique case/principal/version is the retry identity. Old expected versions return 412; a new version creates a distinct job. `GET /exports/{job_id}` reports the pinned version/sequence and current case version so the caller can see later edits. `GET /exports/{job_id}/download` returns the verified immutable JSON package through authentication, with `Cache-Control: no-store` and an append-only download audit. It creates no public access link. The download exchange ID is in `X-Request-ID`; the package itself remains byte-identical.

The JSON audit package contains historical case state/events, publisher source manifests and revision identities, analytical bundle manifests and file hashes. It preserves count limitations and strips internal artifact roots/URIs. Binary exhibits remain pinned authoritative artifacts referenced by their hashes; this format does not embed raw files. A local worker `run_export(connection, job_id, artifact_root)` serializes builds with a PostgreSQL row lock, verifies frozen bundles, publishes the content-addressed artifact before committing completion, and stores a visible failure with no artifact if packaging fails. Process termination rolls back the claim; a retry can recover a staged immutable object. Deployment supplies worker invocation and storage. Shared performance and daemon supervision remain deployment qualification.

Readiness requests and distinct reviewer approvals verify the original pinned bundles again before committing a decision. Missing or tampered evidence returns integrity_failure with the version and approvals unchanged. Duplicate-case checks compare parsed UUID identities, so alternate casing or hyphenless spellings cannot reference the current case.

Export event records contain command deltas, identity/body hash, actor, reason, evidence, versions and timestamps. The package contains one frozen case projection; it does not repeat the cumulative projection in every event. Acceptance checks the UTF-8 sizes of that projection and all event deltas in PostgreSQL before fetching them. A 100 MiB input/output ceiling applies, and operators may lower it using `case_export_limit_bytes`; clients cannot set it. Oversized acceptance returns 429 capacity_exceeded without a job. Workers check stored basis size before fetching it and stream JSON to private staging with a byte limit; exceedance records failed/capacity_exceeded with no artifact. Completed historical jobs remain immutable.

## Iteration 11 browser read contracts

`GET /v1/session` returns the server-verified principal and the normal v1 exchange envelope. `GET /v1/snapshots?limit=100` lists ready published snapshots whose evaluation scope matches an authorized four-dimension claim, with pinned rule/config hashes and active channel or historical label. The list is bounded to 100; it is discovery for the pilot, not a complete archive browser. Neither endpoint trusts browser-provided roles or returns artifact locations.

`GET /v1/signals/{id}/preview?limit=100` verifies the signal's original snapshot and bundle, requires its scope, and returns bounded original publisher rows and normalized contributing rows with physical locators/flags. The maximum is 1000 rows per exhibit and each selected input artifact has a 100 MiB pilot ceiling. Values are textual (null remains null) to retain nonfinite diagnostics and exact source representations. Response metadata discloses the total evidence rows, stored preview rows, requested limit and truncation. Full contributing-row expansion uses the existing durable bounded query contract.
