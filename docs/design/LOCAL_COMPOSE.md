# Local Compose deployment

Approved specification: [issue #73](https://github.com/tauliang/fiscal-sentry/issues/73).

## Goal

From a fresh checkout, run `docker compose up --build -d` at the repository root and open `http://localhost:8080` to use a working local Fiscal Sentry application. Docker with Compose v2 is the only required host runtime. Python, Node, PostgreSQL clients, certificates and an external identity provider must not require manual installation or setup.

The default experience uses clearly labeled fictional data so a new user can follow a lead through evidence inspection, case review and verified export. This is a local evaluation environment. It does not qualify live HHS analysis or establish findings of fraud.

## Current state and scope

Reuse `deploy/Dockerfile`, `deploy/Dockerfile.web`, the locked dependencies, real API, catalog, pipelines and workers. The existing `deploy/compose.yaml` is a shared HTTPS/OIDC deployment that requires host-root validation, secret files and manually applied migrations. Preserve that deployment and its protections; add a separate root-level local Compose profile.

Deliver automatic initialization, local sign-in, seeded analytical publications, automatic query/export processing, durable volumes and a documented lifecycle. Do not run pytest, Vite or the test fixture server as application services. Full-source performance qualification, shared hosting acceptance, new detection rules and automatic activation of conditional money/model/linkage capabilities are outside this epic.

## Acceptance criteria

### Startup and accessibility

- [ ] On a fresh checkout with no `.env`, secret files or initialized volumes, `docker compose up --build -d` builds and starts the complete local application. The command requires no preparatory script or host Python/Node/PostgreSQL tools.
- [ ] `docker compose up --build --wait --wait-timeout 300` succeeds on the documented reference machine after images are built. First-time image download/build time is reported separately from service readiness.
- [ ] `http://localhost:8080` serves the built React UI. `/v1/*` and `/health/*` use the same origin. The host port is configurable without rebuilding images.
- [ ] The host binding defaults to `127.0.0.1:8080`. PostgreSQL, API, workers and orchestration services have no published host ports. Local HTTP requires no certificate setup.
- [ ] Record successful container startup and browser acceptance on Linux x86_64 and Docker Desktop on macOS arm64; document the tested Docker/Compose versions and required RAM/disk. A Docker daemon that cannot access required host mounts is reported as unsupported, not counted as a passing run.

### Initialization and authentication

- [ ] Bootstrap automatically creates storage permissions and runtime secrets, applies every numbered migration through the current schema, and records migration versions/checksums. Fresh initialization, repeat startup and incremental upgrades are tested.
- [ ] A failed or changed previously applied migration prevents dependent services from reporting ready. Initialization does not erase an existing catalog or reapply immutable inserts blindly. Unknown pre-existing schemas fail with recovery instructions.
- [ ] Local sign-in offers two fixed, visibly fictional personas: a scoped analyst and a distinct scoped reviewer. The browser does not accept arbitrary roles/scopes or decode claims to authorize actions. Tokens are short-lived and kept in memory.
- [ ] The local identity mechanism is enabled only by the explicit local deployment profile. Keep the existing shared OIDC checks and loopback-only `auth_mode=local` restriction intact; do not bypass them using forwarded headers or by binding that mode to `0.0.0.0`.
- [ ] No production container exposes `/__test__/*`, depends on test helpers, or prints private keys, bearer tokens, database passwords or signing secrets in logs. Generated secrets stay in private volumes and outside Git/images.

### Working application, not just running containers

- [ ] Default bootstrap publishes deterministic fictional source revisions, qualified count features, an R001 growth lead and immutable evidence. The UI opens an authorized snapshot with an explainable baseline/scoring table and source preview.
- [ ] The local dataset also provides dated status context, a bounded product relationship example and an evidence-backed fictional link proposal. Labels and capability gates preserve program/date boundaries, unknown values and missing identifiers.
- [ ] An analyst can create a case, save factual notes/interpretations/evidence requests, triage it and start review. A different reviewer can approve its frozen readiness basis; a material edit invalidates the earlier approval.
- [ ] Contributing-row/role-co-occurrence queries and case exports complete through continuously running workers without test controls, manual database edits or an operator invoking the worker. UI status exposes queued/running/complete/failed outcomes.
- [ ] An export can be downloaded through the UI with its hash/byte verification intact. It retains its pinned snapshot and case version after a later edit or release activation.
- [ ] Human link acceptance records a new identity view without inventing a missing source NPI or rewriting old case evidence. Live money, model promotion and probabilistic matching remain explicitly gated.

### Persistence, configuration and failure handling

- [ ] PostgreSQL, immutable artifacts, scratch/fixture storage and any enabled Dagster state use separate persistent volumes. Application processes use a non-root UID with write access only to their designated stores.
- [ ] Restart and `docker compose down` followed by `up` preserve cases, events, publications and evidence. Repeated bootstrap does not duplicate seeds, rotate persisted identities unexpectedly or overwrite user-created records. `down` is nondestructive; `down -v` is documented as the explicit destructive reset.
- [ ] Default startup needs no downloaded HHS dataset and performs no automatic multi-gigabyte download. Document an optional external raw-data configuration using `HHS_DATA_ROOT`; mount real source files read-only, disable demo seeding against that root, and require explicit qualification/publication before presenting live results. Raw data and generated artifacts never enter Git or image build contexts.
- [ ] A database outage, bootstrap failure, unwritable volume, unavailable evidence or worker crash produces a visible failure/unavailable state. Recovery preserves immutable evidence and reconciles accepted jobs without duplicate decisions or a false clean result.
- [ ] Changing the host port and local resource limits works without rebuilding images. A port collision or invalid configuration has an actionable diagnostic. Demo-only configuration cannot silently relax the shared deployment's authentication or mount-validation rules.

### Verification and documentation

- [ ] Unit/integration tests achieve at least 80% branch-inclusive coverage for new/changed Python application modules; changed UI modules meet the existing per-module 80% coverage gates. The actual Compose/browser lifecycle has separate acceptance tests; YAML checks and mocked Docker tests alone are insufficient.
- [ ] Record clean-volume startup, second startup, persistence, migration failure, denied scope, worker recovery and verified-export results. Keep a Linux Compose smoke job in CI and document the macOS acceptance run. CI that cannot start because of account billing is recorded as blocked.
- [ ] README and a local runbook show start, readiness checks, logs, stop, restart, reset, port/resource overrides, external raw-data configuration and troubleshooting. Add implementation evidence and the iteration ledger entry. No manual undocumented prerequisites remain.

