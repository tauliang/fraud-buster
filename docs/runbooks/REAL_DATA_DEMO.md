# Actual public HHS data demonstration

The `review-demo` launcher displays native provider dossiers admitted by the
bounded screening importer. Data provenance is `actual_public_hhs`; workflow
mode is `demonstration`; `independent_human_review` is always `false`. Historical
service-month aggregates do not establish current billing, fraud, improper
payments, loss, service units, payer state or adjudication. Unavailable models,
peer qualification and external records remain explicit gaps.

The launcher never imports, migrates, resets or seeds data. Prepare the isolated
runtime first, complete [screening intake](SCREENING_INTAKE.md), and retain its
native receipt outside Git. No HTTP registration or test routes are installed.
The unchanged fictional local profile remains a separate evaluation option.

## Operator configuration

Keep configuration, source files, CAS artifacts, receipts, database credentials,
exports and recordings outside the checkout. Use canonical absolute nonsymlink
paths and existing disjoint raw/build/artifact directories. Database and cursor
secret files must have mode `0600`; the cursor secret needs at least 32 bytes.
The server generates its RSA token key in memory at startup; it never reads,
writes or prints a JWT signing key. Tokens expire after 30 minutes. Restarting invalidates previous demo tokens.

Create a private JSON configuration like this, substituting operator-owned paths:

```json
{
  "contract_version": 1,
  "actual_public_data": true,
  "settings": {
    "HHS_DATA_ROOT": "/private/operator/raw",
    "FRAUD_SCOUT_BUILD_ROOT": "/private/operator/build",
    "FRAUD_SCOUT_ARTIFACT_ROOT": "/private/operator/artifacts",
    "FRAUD_SCOUT_ANALYTICS_MEMORY_LIMIT": "256MiB",
    "FRAUD_SCOUT_SPILL_LIMIT": "256MiB"
  },
  "database_url_file": "/private/operator/secrets/database_url",
  "cursor_secret_file": "/private/operator/secrets/cursor_secret",
  "owner_file": "/private/operator/runtime/owner.json",
  "receipt_path": "/private/operator/intake-receipt.json",
  "provider_source_roots": ["/private/operator/raw"],
  "cohort": "hhs-screen-2026-12-11",
  "port": 8093,
  "frontend_root": "/absolute/checkout/web/dist",
  "data_scopes": [
    {"dataset":"hcpcs","program":"Medicaid","provider_role":"billing","cohort":"hhs-screen-2026-12-11"},
    {"dataset":"enrollment","program":"Medicaid","provider_role":"provider","cohort":"hhs-screen-2026-12-11"},
    {"dataset":"revoked","program":"Medicare","provider_role":"provider","cohort":"hhs-screen-2026-12-11"}
  ]
}
```

The primary `hcpcs/Medicaid/billing` scope is required. The other two scopes are
optional and needed only for separately attached enrollment/revocation context.
All scopes use the explicit cohort above; extra scopes and request-supplied
roles, scopes or person IDs are refused. Both personas and readiness use the same
bounded server configuration. Without `data_scopes`, only the primary scope is
minted; a case with additional context then correctly fails whole-case access.

The adopted database must have literal host `127.0.0.1`, port `55493`, database
`fraud_scout_epic93`, and matching owner metadata with purpose
`epic93-owned-isolated-ui-demo` and the current operator UID. Database URI query
parameters are refused. Alternatively specify `schema` with a dedicated safe
identifier, omit `owner_file`, and use an explicit loopback database URI. Never
reuse `public` or an arbitrary nonempty schema. Bootstrap refuses unknown schema
contents. The same connection factory pins the selected schema on every API and
worker acquisition.

Configuration fields are strict. Only resource limits and the three storage
roots belong in `settings`; authentication and bind settings are fixed by the
launcher. `person_authority_file`, `person_authority`, and environment authority
mappings cannot enable human qualification. The factory also removes authority
adapters from injected settings/services without modifying the original app's
configuration. The two demonstration accounts are never represented as two
verified people.

## Prepare and launch

From the checkout, with the project Python environment active, prepare only the
owned database/schema using `load_demo_config`, its `connection_factory`, and
`bootstrap_local(connection, settings)`. The loader supplies the repository's
migration directory. Applied migration checksums must remain intact. Set up the
source intake using the same roots, schema and fixed operator subject; its
receipt must account for every one of the 24 accepted/duplicate records with no
failures. Replaying intake preserves case work and reports duplicates.

Build the frontend once, then launch the app:

```sh
cd web
npm ci
npm run build
cd ..
fraud-scout import-screen --config /private/operator/intake.json --receipt /private/operator/intake-receipt.json
fraud-scout review-demo --config /private/operator/review-demo.json
```

Use a supported Node runtime from `web/package.json`. The optional
`frontend_root` serves compiled assets after API/demo/health routes. Omitting it
leaves an API-only app. The CLI always binds literal `127.0.0.1`; proxy-header
trust is disabled. Host validation and peer-address loopback checks protect the
unauthenticated demo configuration/token routes. Port `8080` is refused to avoid
replacing an ordinary local service; choose a confirmed-free dedicated port.

The CLI manages one existing query/export worker in its application lifespan,
with the exact validated settings and connection factory. Do not start a second
worker for this runtime. Press Ctrl-C in this launcher to stop the API and its
owned worker; do not kill unrelated PostgreSQL or application processes.

`/health/ready` returns 503 unless migrations, the native receipt, all ordered
case/dossier pins and bounded artifacts, current case scopes, external raw-root
access, and worker heartbeat pass. It never trusts a receipt count alone or falls
back to fictional data. Full original-source verification happens at admission
and material export. Legitimate claim, triage, assessment and reopen actions do
not invalidate the original intake identity.

## Browser walkthrough and recording

Open `http://127.0.0.1:8093`, choose a demonstration persona, and begin at Cases.
Claim an unassigned intake case, inspect the pinned provider dossier, draft a
records request, attach an independently reproduced provisional context exhibit,
and record an assessment with a reason prefixed `Demonstration:`. Draft requests
send nothing. No automatic provider contact or report-URL fetch occurs.

Keep the original nine-month released-line calculation and limitations visible.
Expand **Publisher source coordinates** or **Technical coverage and provenance**
when needed; the bounded source preview does not replace the full pinned row map.
Infinity's original U0003 window precedes the dated action; a later post-action
exhibit has its own scope/window and does not rewrite that origin. T1021 peer
intensity is a provisional within-cell lines/beneficiary ratio, not hours, visits,
units or a sum of unique beneficiaries. Native row-map cells contain released
lines and do not supply that beneficiary denominator.

Use the independent-review controls to show the missing verified-person mapping
gate candidly. Successful qualified two-person agreement/disagreement belongs in
isolated behavioral fixtures with explicit synthetic attestations. The actual
runtime cannot complete qualified independent human review, regardless of account
switching. Freeze/download an unresolved investigation packet and read its
acceptance-time qualification and evidence gaps without claiming a finding.

Record only the viewport and narration after sign-in. Keep tokens, developer
tools, session responses and secrets out of the recording. Store video,
transcript/narration, native receipts and resulting exports in the private demo
directory. Record the exact code commit, configuration identity and reproduction
commands alongside private media. A post-recording code fix requires revalidation
and refreshed media as appropriate; do not commit private source or recording
contents to establish provenance.
