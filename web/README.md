# Analyst workspace

Follow the [analyst workflow](../docs/runbooks/analyst-workflow.md) to investigate a lead, document findings, hand it to an independent reviewer and preserve a decision. The [local walkthrough](../docs/runbooks/local-compose.md#follow-a-fictional-lead) uses fictional cases.

Use Node 24.19.0 (`.node-version`) and the committed npm lockfile:

```sh
npm ci
npm run coverage
npm run build
npm run dev
```

The development server binds to loopback and proxies `/v1` to `http://127.0.0.1:8081` (override with `FRAUD_BUSTER_API_PROXY`). Run the configured FastAPI application with its existing PostgreSQL, artifact store, OIDC and worker services. Production hosting must serve the built `dist` directory and proxy `/v1` to the same authenticated origin; do not expose an unconfigured development server.

Sign in with a verified OIDC bearer token, or use the server's explicitly configured loopback local identity. Tokens and review drafts stay in memory; refreshing or signing out discards them. The UI never decodes claims to grant access. Server authorization remains authoritative for every read, command and download.

Snapshots come from authorized published releases. Evidence and case views use their pinned snapshot IDs. Missing and suppressed counts appear as unavailable; amounts are source diagnostics. Source preview requests return at most 100 rows per exhibit. Contributing-row and role co-occurrence requests use the existing bounded query jobs; refresh shows their durable status and configured limits. The co-occurrence table caps its visible neighborhood at 100 nodes and 500 edges and makes no ownership claim. Workers must process accepted query and export jobs; queued work is visible until they do.

Vitest enforces at least 80% statements, branches, functions and lines **for every production module**, excluding only the DOM entry point and test helpers. Fixtures use fictional identities and immutable analytical inputs. Real API/PostgreSQL browser acceptance is documented with the case workflow.

## Real browser acceptance

```sh
# From the repository root, first install locked Python development dependencies.
uv sync --locked --python 3.12.14
uv pip install --require-hashes -r requirements/models.lock
cd web
npm ci
npx playwright install chromium
npm run e2e
```

Put PostgreSQL `initdb` and `pg_ctl` on PATH or supply `FRAUD_BUSTER_TEST_DATABASE_URL` pointing to an isolated test database. Playwright starts a loopback API fixture and Vite server, creates a fresh database schema, signs fictional OIDC identities, builds actual synthetic Parquet/dbt publications, and invokes real query/export workers. Test-only control routes exist exclusively in `tests/integration/browser/serve.py`; the production application has none. Tests shut the server down before database cleanup. Unit tests and acceptance use no live HHS data or saved private notes.
