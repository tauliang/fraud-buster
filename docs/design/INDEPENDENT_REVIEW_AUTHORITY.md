# Independent review identity and disclosure

`case_scope_after_both_v1` conceals every saved first pass, including the author's,
until both bound reviewers submit. Ordinary case and event JSON always contain
only opaque round/record IDs and safe status. Private command hashes never enter
ordinary events. Disclosed historical opinions remain visible to fully scoped
readers with stale/unqualified labels after material edits or authority changes.
The question is the same for both reviewers: the case-wide conclusion on the
frozen material, including all recorded assessments. Agreement on `unresolved`
does not qualify readiness. A disagreement needs explicit adjudication by a third
verified person; unresolved adjudications remain in append-only history.

The application database credential is trusted and must not be offered to general
read clients. Migration 015 revokes PUBLIC table access and guards immutable
protected records. Only the dedicated service reads protected tables. No HTTP
endpoint registers people or accepts identity attestations.

## Operator composition

Shared OIDC startup accepts the optional `FRAUD_BUSTER_PERSON_AUTHORITY_FILE`
environment setting in addition to the existing strict runtime allowlist. Mount
an operator-controlled JSON file read-only to the service and set that variable
to its absolute path. The registry is validated at app creation and re-read on
every resolution so removals, revisions and expiry take effect without restart.
The file is at most 1 MiB with at most 4096 unique `(namespace, sub)` bindings.
An empty, valid deployment file is:

```json
{"contract_version": 1, "bindings": []}
```

Each binding requires `namespace`, `sub`, stable opaque `person_id`,
`authority_id`, `revision`, `attestation_ref`, `verified_human: true`, and
ISO timestamp strings `valid_from` and `valid_until` with timezone offsets and a
strictly increasing bounded interval. The operator or trusted IdP must actually
attest that these are people and link aliases to the same person. Account IDs,
emails, role claims and generated IDs do not establish personhood. Attestation
references may locate private operator records; those references stay protected
and are omitted entirely from HTTP/export binding metadata.

For OIDC the namespace is the exact configured and verified `oidc_issuer`.
Request bodies and token `namespace`, issuer-like or person claims cannot choose
a registry. `Principal` and legacy session JSON are unchanged. Programmatic local
composition must supply an explicit server-owned `person_identity_namespace` in
settings. Shared startup still requires OIDC.

A trusted IdP adapter may instead implement `resolve(namespace, sub) -> dict | None`
and be supplied as `services['person_authority']` to `create_app`. Its dict follows
the binding schema above; `None` means missing/revoked/unavailable attestation.
The service rechecks namespace, subject, human attestation, interval and complete
snapshot equality. The adapter must query a trusted authority; it must never
construct a binding from caller claims. `settings['person_authority_file']` selects
the file adapter when configured. Missing configuration fails closed for human
qualification. The actual demo configuration contains no person mappings.

Round participants are snapshotted and both are rechecked before submission,
comparison, adjudication and readiness. Readiness requests also freeze the
submitter binding in a protected append-only table; an approver's live person
must differ from the submitter's, including aliases. Provider-origin cases,
including mixed signal/provider cases, require current qualified independent
review. Legacy signal/cluster readiness contracts and their hashes are unchanged.
Passive expiry does not rewrite old audit events or the authoritative case state;
current qualification is computed in the protected view and at readiness/export
acceptance. The review view is the current qualification indicator.

## Bounds and historical exports

A case has at most 100 retained rounds and each round has two immutable first
passes and at most 20 adjudications. Starting round 101 fails atomically. The
complete review view checks stored count and fails closed on overflow rather than
silently omitting history. There is no truncated export variant.

Export acceptance, under the case lock, freezes the same case-reader disclosure
policy separately from the authoritative case/event basis. Pending exports omit
all first-pass content forever. Workers and downloads read only the frozen basis
and never hydrate opinions from live protected records. Acceptance checks current
and frozen round scopes; retrieval checks current case and frozen packet scopes.
Disclosed rounds carry a scrubbed `frozen_material` snapshot, an opaque
`internal_material_hash`, and `public_material_hash_version: 1`. Recipients can
recompute `canonical_id("independent_public_material_v1", frozen_material)`
without private paths. SQL byte preflight bounds snapshots/opinions before they
are materialized; the combined case, event and review input also fits the export
budget. `disclosure_cutoff_case_version` pins acceptance. The added view
participates in the existing input/output budgets and export hash.
A historical receipt remains a safe immutable acknowledgment and does not assert
fresh qualification. Software fixtures and demonstration actions do not prove
that actual independent human reviewers have participated.

## Finding an assigned first pass

A reviewer can select **My first passes** in **Cases**. The corresponding
`GET /v1/cases?view=first-pass` requires a current verified binding for the
signed-in account. The queue checks the active round, the caller's own
unsubmitted slot, access to the case and the scope of every frozen round
before counting or paging. It returns ordinary case summaries. A task in
this list means an assignment exists. The protected case view checks the
other bindings and current evidence before offering a decision.

Only the protected interactive GET may add `viewer_action` to the current
round. Its values are `submit` and `adjudicate`. The field is absent when
neither action is available and is excluded from frozen exports. The separate
`awaiting-review` view tracks submitted readiness requests. Its optional
`awaiting_readiness` flag carries no conclusion or reviewer identity.
