# Local Docker evaluation

Use this profile to explore fictional leads, inspect their original fields, review cases and download verified exports. A count signal warrants investigation; it does not establish fraud. Real HHS qualification and shared hosting have separate gates.

## Start and check readiness

For an existing installation, follow the [upgrade guide](upgrade.md) before rebuilding.

Install Docker with Compose v2. The tested Docker Desktop allocation is 8 GiB RAM; allow at least 20 GiB free disk for images and build cache. Downloads and local image caching affect the first build. No host Python, Node, PostgreSQL client, identity provider or certificate setup is required to run the application.

From the repository root:

```sh
docker compose up --build -d
docker compose ps
docker compose logs --tail 50 bootstrap api query-worker
```

Open [http://localhost:8080](http://localhost:8080). To wait for readiness in the terminal:

```sh
docker compose up --build --wait --wait-timeout 300
```

The 300-second readiness allowance is for built images. Cold downloads/builds take additional time. Readiness verifies migration checksums, the completed bootstrap receipt, frozen seed artifacts and a worker heartbeat. The heartbeat expires after 120 seconds, allowing bounded queries to finish. Failed dependencies return unavailable rather than an empty successful analysis.

Only `127.0.0.1:8080` is published. PostgreSQL, API and workers remain private. The local API accepts localhost/loopback Host headers. The existing shared HTTPS/OIDC profile remains at `deploy/compose.yaml` and uses its existing deployment wrapper.

## Follow a fictional lead

This exercise covers one signal and a second readiness review. For provider dossiers, cluster assessments and independent opinions, see the [analyst workflow](analyst-workflow.md).

1. Choose **Try fictional analyst**. Inspect the R001 lead ending in September 2018. Check its baseline and scoring months, then choose **Show source preview**. Try **View contributing rows** and **View role co-occurrence** one at a time. Use **Refresh query** to see each result.
2. Choose **Create case with this signal**. Record the case ID. Separate the factual observation in **Review note** from your **Interpretation** and **Evidence request**. Enter a **Decision rationale** for each action. Choose **Save review note**, **Triage case** and **Start review** in order. Enter a **Readiness conclusion** and choose **Request second review**.
3. Sign out and choose **Try fictional reviewer**. Under **Cases**, select **Awaiting review** and **Apply case filters**. Open the matching case and check its ID, evidence and conclusion. Enter a **Decision rationale** and choose **Approve readiness**. The submitter cannot approve it.
4. Return as the analyst. Open the same case under **Assigned to me**. Choose **Request pinned export**, then **Refresh export** until complete. Change the analytical snapshot and confirm the case retains its attached snapshot. Save a new material note with a rationale to invalidate the approval. Download the earlier export to check its version and verify its contents.
5. Under **Providers**, use prescribing NPI `1999999984`, raw NDC `00123456789`, and February 2020. Unknown counterparties stay in coverage instead of becoming invented edges. Status reconciliation shows the observed reference date and separate Medicare/Medicaid context.
6. The starting-points panel provides the fictional proposal ID. Open it under **Link review** as the reviewer. Accepting or rejecting it records an identity-view version and preserves the missing source NPI. Live matching, monetary analysis and model promotion remain gated.

Personas have server-defined roles and scopes restricted to fictional data. They use locally generated RSA signatures through the existing JWT verification path. Tokens expire after ten minutes and remain in browser memory. Sign out to switch personas; a browser reload requires signing in again. This deliberately accessible local sign-in is for evaluation, not shared deployment.

## Storage and lifecycle

The default project is `fraud-buster-local`. Its separate named volumes hold PostgreSQL, immutable artifacts, scratch space, generated fixtures and private credentials. A short root initializer prepares permissions; catalog bootstrap, API and worker processes run as UID/GID 10001. Application services drop Linux capabilities and use read-only container filesystems. The API reads published artifacts; the worker writes query/export outputs.

The credential volume contains the database password/connection secret, cursor secret and signing key. Files are private and generated on first startup; repeat startup keeps them. Do not print or commit their contents. Back up credentials together with the catalog and artifacts if you need a recoverable local store. A catalog-only backup does not preserve the local signing identity.

```sh
# Restart services while retaining state.
docker compose restart
# Remove containers and networks; retain all named volumes.
docker compose down
# Recreate services with the same cases, audit events and artifacts.
docker compose up --wait --wait-timeout 300
# Inspect service logs without displaying secret files.
docker compose logs --tail 100 bootstrap api query-worker
```

**Destructive reset:** `docker compose down --volumes` deletes this project's cases, publications, artifacts and credentials. Use it only for a disposable store you intend to discard. External raw bind mounts are not deleted. Never use reset as a shortcut for a failed upgrade of valued data.

Migrations execute transactionally under an advisory lock and record SQL checksums. A failed migration rolls back; missing/changed applied SQL prevents readiness. Untracked existing schemas, including views, domains and functions, are refused. Use a fresh local project or a verified restore of a tracked local store. Automatic adoption of an earlier shared schema is not supported. Changed seed versions also require explicit upgrade review or a disposable reset; they never overwrite cases.

## Port and resource overrides

Use an unused port such as 8082 for the fictional demo. The [G0463 demo](real-data-demo.md) uses 8181 by default. These overrides take effect at startup.

```sh
FRAUD_BUSTER_PORT=8082 FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT=512MiB FRAUD_BUSTER_SPILL_LIMIT=2GiB \
  docker compose up --wait --wait-timeout 300
```

Open <http://localhost:8082> for this example. For durable overrides, copy `.env.example` to `.env` and edit it. The example has no credentials. Defaults are two analytical threads, 256 MiB analytical memory and 1 GiB spill. Container limits are 2 GiB bootstrap, 1 GiB API and 2 GiB worker. Seed features round memory and spill down to whole decimal MB. Registered queries apply the byte ceilings directly. Leave memory and disk headroom. Invalid budgets fail before application startup. Keep the same overrides and project name for later lifecycle commands.

## Optional external HHS files

To screen four downloads and open G0463, use the [real-data launcher](real-data-demo.md). For a manual read-only mount with no automatic screening, use a separate project and port.

```sh
export HHS_DATA_ROOT=/absolute/path/to/hhs/raw
FRAUD_BUSTER_PORT=8183 docker compose -p fraud-buster-external -f compose.yaml -f deploy/compose.raw.yaml \
  up --build --wait --wait-timeout 300
```

The directory must already exist, be readable by the container and be available to the Docker daemon. The override disables fictional seeding and binds raw files read-only; scratch, artifacts, credentials and catalog retain their separate named volumes. It never downloads, qualifies or publishes real sources automatically. An empty authorized snapshot list is expected until explicit qualification and publication. Local personas remain limited to fictional scopes; use the shared OIDC deployment for authorized real-data review.

Docker Desktop must be allowed to share the source directory. A remote Docker context sees the daemon's filesystem, which can differ from your host. A failed mount is unsupported until corrected, not successful data access. The shared profile continues to require `scripts/deploy_pilot.py` host-root checks and existing OIDC/secret configuration.

## Troubleshooting

| Symptom | Check / recovery |
|---|---|
| Port already in use | Choose `FRAUD_BUSTER_PORT`; stop only the process/project you own. |
| Bootstrap exits nonzero | Read bootstrap logs; fix permissions, invalid budgets or migration/seed conflicts. Preserve valued volumes. |
| Missing or corrupt evidence | Readiness/evidence routes fail closed. Restore matching verified artifacts; do not edit immutable objects. |
| PostgreSQL unavailable | Check database logs and restart it; catalog-backed requests report unavailable while it is down. |
| Worker unavailable or job remains queued | Check worker logs and health, then restart it. Accepted jobs remain durable; existing lease/session fencing governs recovery. |
| Partial credentials | Restore the full private credential volume or explicitly reset a disposable project. Startup does not rotate a partial secret store. |
| External mount inaccessible | Check the selected Docker context, file sharing and source permissions. No fixture substitutes for a failed external mount. |

## Development acceptance

Development tests need the documented Python/Node environment and Chromium; these are not application runtime prerequisites. Run Python/UI coverage and the existing browser suite as described in the developer docs. Real Compose acceptance uses unique disposable projects:

```sh
FRAUD_BUSTER_COMPOSE_ACCEPTANCE=1 python -m pytest tests/integration/deployment/test_lifecycle.py -q
```

It builds containers, checks persistence, database/migration failures, denied identities, process-crash recovery and the compiled browser journey, then removes only its own generated volumes. `FRAUD_BUSTER_ACCEPTANCE_PORT` defaults to 18073; change it for parallel runs. Without opt-in, these five tests are explicitly skipped and do not count as platform acceptance. The separate `web` command `npm run e2e:compose` targets a running local stack; `FRAUD_BUSTER_COMPOSE_URL` selects its URL. Browser traces are disabled because authentication response bodies contain bearer tokens; saved lifecycle diagnostics are redacted.

See [Epic 19 evidence](../implementation/EPIC19.md) for measured results and remaining platform/CI gates.
