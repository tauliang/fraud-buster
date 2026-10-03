# Analyst workspace

Use Node 24.19.0 (`.node-version`) and the committed npm lockfile:

```sh
npm ci
npm run coverage
npm run build
npm run dev
```

The development server binds to loopback and proxies `/v1` to `http://127.0.0.1:8081` (override with `FISCAL_API_PROXY`). Run the configured FastAPI application with its existing PostgreSQL, artifact store, OIDC and worker services. Production hosting must serve the built `dist` directory and proxy `/v1` to the same authenticated origin; do not expose an unconfigured development server.

Sign in with a verified OIDC bearer token, or use the server's explicitly configured loopback local identity. Tokens and review drafts stay in memory; refreshing or signing out discards them. The UI never decodes claims to grant access. Server authorization remains authoritative for every read, command and download.

Snapshots come from authorized published releases. Evidence and case views use their pinned snapshot IDs. Missing and suppressed counts appear as unavailable; amounts are source diagnostics. Source preview requests return at most 100 rows per exhibit. Contributing-row and role co-occurrence requests use the existing bounded query jobs; refresh shows their durable status and configured limits. The co-occurrence table caps its visible neighborhood at 100 nodes and 500 edges and makes no ownership claim. Workers must process accepted query and export jobs; queued work is visible until they do.

Vitest enforces at least 80% statements, branches, functions and lines **for every production module**, excluding only the DOM entry point and test helpers. Fixtures use fictional identities and immutable analytical inputs. Real API/PostgreSQL browser acceptance is documented with the case workflow.
