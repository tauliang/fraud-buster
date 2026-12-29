# Review historical HHS screening leads

Use this walkthrough to show how an analyst can trace a change in released claim
lines to the publisher's data, document an alternative explanation and preserve
the evidence for follow-up. The 24 selected records are leads. The aggregates
cannot establish current billing, service units, adjudication, payer state,
fraud, improper payments or loss.

**Before you start**, confirm you have the original Medicaid spending Parquet,
the seven frozen [screening inputs and their trusted digests](SCREENING_INTAKE.md),
and the matching selection metadata. The repository alone cannot reconstruct
this intake. For a rehearsal without those files, use the
[fictional local demo](local-compose.md).

## Operator configuration

Use a dedicated local PostgreSQL database. As the role that will run the demo,
create an empty schema once in that database.

```sql
CREATE SCHEMA screening_demo;
```

Keep operator files outside the checkout. Replace `/private/operator` in both
JSON files and the shell commands with the same canonical absolute directory.
Replace `/absolute/checkout` with the checkout's absolute path. Avoid symlinks.
Create disjoint directories for readable `raw`, writable `build` and writable
`artifacts`. Prepare two private files with mode `0600` under `secrets/`.

- `database_url` holds the PostgreSQL URI for the isolated database. Use literal
  host `127.0.0.1`, with no query parameters or fragment.
- `cursor_secret` holds at least 32 random bytes. The server generates a separate
  RSA signing key in memory. Demo tokens expire after 30 minutes or a restart.

Save the [intake configuration](SCREENING_INTAKE.md#operator-configuration) as
`intake.json` and the following as `review-demo.json` in the operator directory.

```json
{
  "contract_version": 1,
  "actual_public_data": true,
  "settings": {
    "HHS_DATA_ROOT": "/private/operator/raw",
    "FRAUD_BUSTER_BUILD_ROOT": "/private/operator/build",
    "FRAUD_BUSTER_ARTIFACT_ROOT": "/private/operator/artifacts",
    "FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT": "256MiB",
    "FRAUD_BUSTER_SPILL_LIMIT": "256MiB"
  },
  "database_url_file": "/private/operator/secrets/database_url",
  "cursor_secret_file": "/private/operator/secrets/cursor_secret",
  "schema": "screening_demo",
  "receipt_path": "/private/operator/intake-receipt.json",
  "provider_source_roots": ["/private/operator/raw"],
  "cohort": "hhs-screen-2026-12-11",
  "port": 8093,
  "frontend_root": "/absolute/checkout/web/dist"
}
```

Both configurations default to the primary `hcpcs/Medicaid/billing` scope.
For separately attached reference evidence, add the same approved
[`data_scopes` entries](SCREENING_INTAKE.md#operator-configuration) to both.
Readiness and both personas require access to the entire case. HTTP requests
cannot add roles, scopes or verified person identities. The launcher fixes
authentication and bind settings and disables person-authority mappings.

The alternative `owner_file` mode is separate from this procedure. It requires
the current operator UID, purpose `epic93-owned-isolated-ui-demo` and the owned
database `fraud_buster_epic93` at `127.0.0.1:55493`. Keep the dedicated
`screening_demo` schema throughout this walkthrough.

## Prepare and launch

**1. Build the UI first.** From the checkout root, use uv and a Node.js version
supported by [web/package.json](../../web/package.json). The demo configuration
loader checks the frontend directory before opening a database connection.

```sh
export BUSTER_DEMO_DIR=/private/operator
uv sync --locked --python 3.12.14
npm --prefix web ci
npm --prefix web run build
```

**2. Check both configurations and apply migrations.** Run this in the same
shell. It checks the selected schema before applying checksum-pinned migrations.
Stop on any error. The general local bootstrap command seeds fictional data,
so this procedure calls only the migration functions.

```sh
.venv/bin/python - <<'PY'
from os import environ
from pathlib import Path
from fraud_buster.operations.bootstrap import bootstrap_local, verify_migrations
from fraud_buster.operations.review_demo import connection_factory, load_demo_config
from fraud_buster.operations.screening_intake import load_intake_config

root = Path(environ["BUSTER_DEMO_DIR"])
demo, _ = load_demo_config(root / "review-demo.json")
intake = load_intake_config(root / "intake.json")
for key in ("database_url", "schema", "raw_root", "build_root", "artifact_root"):
    if demo[key] != intake["settings"].get(key):
        raise SystemExit(f"Configurations disagree on {key}")
if demo["schema"] != "screening_demo" or demo["cohort"] != intake["cohort"]:
    raise SystemExit("Check the dedicated schema and cohort")
if demo["provider_source_roots"] != list(map(Path, intake["provider_source_roots"])):
    raise SystemExit("Check source read permissions")

def scope_set(scopes):
    return {frozenset(scope.items()) for scope in scopes}

if scope_set(demo["demo_data_scopes"]) != scope_set(intake["actor"]["data_scopes"]):
    raise SystemExit("Check the approved scopes for each configuration")
if demo["intake_receipt"] != root / "intake-receipt.json":
    raise SystemExit("Check the intake receipt path")
if not (demo["frontend_root"] / "index.html").is_file():
    raise SystemExit("Build the frontend first")

connect = connection_factory(demo)
with connect() as db:
    if db.execute("SELECT current_schema()").fetchone()[0] != "screening_demo":
        raise SystemExit("Check schema existence and permissions")
    result = bootstrap_local(db, demo)
    verify_migrations(db, demo)
    print(result)
PY
```

**3. Admit the selection once.** The importer checks the full original source.
Allow time for this step before the meeting. On an empty schema expect 24
accepted records and zero failures. Stop if the command fails. For an existing
intake use the [separate replay receipt](SCREENING_INTAKE.md#run-and-replay)
to preserve the successful readiness receipt.

```sh
.venv/bin/fraud-buster import-screen --config "$BUSTER_DEMO_DIR/intake.json" --receipt "$BUSTER_DEMO_DIR/intake-receipt.json"
```

**4. Start the server.** On subsequent runs with a prepared intake, set
`BUSTER_DEMO_DIR` in the current shell and start here. The launcher serves the
built UI and runs one query/export worker. It never migrates, imports, seeds
or resets cases. Press Ctrl-C in this terminal to stop both services.

```sh
.venv/bin/fraud-buster review-demo --config "$BUSTER_DEMO_DIR/review-demo.json"
```

Check readiness in a second terminal. Use the configured port if you changed it.

```sh
curl --fail --show-error http://127.0.0.1:8093/health/ready
```

Wait for HTTP 200 and confirm `data_provenance` is `actual_public_hhs`,
`workflow_mode` is `demonstration` and `independent_human_review` is `false`.
A 503 can indicate a missing worker heartbeat, unavailable
raw data, migration or receipt mismatch, damaged artifacts, mismatched case
or dossier identities, or insufficient scope. Health checks inspect all 24
cases. Full source verification occurs at intake and material export. The
launcher binds only to `127.0.0.1`, rejects port `8080` and checks the host and
peer address. Keep the unauthenticated demo sign-in local.

## Browser walkthrough and recording

1. Open [the local app](http://127.0.0.1:8093), verify the **Actual public HHS
   data** label and choose **Try demonstration analyst**. **Cases** opens on
   **All authorized cases**. A fresh intake shows 24 unassigned cases.
2. Enter `T1021` in **HCPCS code** and `2022-05` in **Window end month**.
   Choose **Apply case filters** and open the matching case. Compare the three
   scoring months with the previous six months. Expand **Publisher source
   coordinates** to show where the released lines came from.
3. On an unassigned case, enter a **Decision rationale** beginning with
   `Demonstration:` before each action. Choose **Claim case**, **Triage case**
   and **Start review** in sequence. If the case is already in review, show its
   history. Intake replay preserves earlier work.
4. Under **Tracked evidence requests**, ask whether billing or reporting
   practices changed. Enter the records needed, a demonstration owner and a
   new decision rationale. Choose **Save request draft**. Drafts send nothing.
5. Under **Investigation assessments**, separate observed counts from your
   interpretation. Record alternative explanations, evidence gaps and what
   would resolve them. Keep the outcome `unresolved` and use **Record provider
   assessment** with a demonstration rationale. Show the verified-person
   requirement. Switching accounts cannot qualify a second reviewer.
6. Choose **Request pinned export**, then **Refresh export** until complete.
   Use **Download verified readable summary** when available or **Download
   verified export** for the packet. Check the pinned case version and the
   limits on what the evidence supports.

If you have independently reproduced supplemental exhibits, attach them as
provisional records before the assessment and explain their limits. The T1021 peer
ratio uses lines per beneficiary within a cell. It cannot establish visits,
hours or unique beneficiaries across months. For U0003, the original window
precedes the dated action. Keep any later activity in a separate exhibit with
its own dates and scope.

Record only the signed-in viewport and narration. Keep tokens, session
responses, developer tools and secrets off screen. Store exports, recordings,
transcripts, receipts, commit and reproduction steps outside Git. Recheck the
walkthrough and refresh affected media after changes.
