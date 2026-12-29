# Upgrade an existing Fraud Buster installation

A new installation can use the [local defaults](local-compose.md). If you have saved cases, **record the old Compose settings before you rebuild**. Docker uses the project name to select volumes. A different name starts an empty catalog. Evidence receipts also contain absolute paths inside the containers.

## Before switching versions

1. Record the running project name with `docker compose ls`. From the previous checkout, inspect `docker compose config` privately. For a shared pilot, use `python scripts/deploy_pilot.py config`. Record the database name, role and the parent directory of the container's raw, build and artifact mounts. Keep rendered configuration out of Git.
2. Pause scheduling and new requests. Let active runs, dispatches, exports and recovery jobs finish. The job identifiers, Dagster tags and review lock changed. Stop the old services before you start new writers.
3. [Back up and verify](deployment.md#backup-and-isolated-restore) the database, artifact store, credentials, raw source locations and Dagster state together. Keep the original checkout and settings. Never remove volumes during an upgrade.

## Update the checkout and configuration

Use `git remote set-url origin https://github.com/tauliang/fraud-buster.git` for an HTTPS clone. The checkout folder can keep its name. Install the [locked Python environment](../implementation/LOCAL_DEVELOPMENT.md) and rebuild the [browser application](../../web/README.md) or use the container build. The command is `fraud-buster` and Python imports start with `fraud_buster`.

Update the application setting names in your private environment, service units, scripts and intake JSON to use the `FRAUD_BUSTER_` prefix. Compare them with [the local example](../../.env.example) and [shared example](../../deploy/shared.env.example). Keep your existing values, including the registered OIDC audience. `HHS_DATA_ROOT`, `DATABASE_URL` and `DATABASE_URL_FILE` keep their names. The [24-case walkthrough](REAL_DATA_DEMO.md) uses `BUSTER_DEMO_DIR`. The [four-file G0463 walkthrough](real-data-demo.md) uses `HHS_DATA_ROOT` and a separate Compose project, `fraud-buster-real-demo` by default.

For an existing Compose project, set the following in the shell that runs Compose or the pilot wrapper. Replace the examples with the values you recorded.

| Setting | Example | What it preserves |
| --- | --- | --- |
| `COMPOSE_PROJECT_NAME` | `prior-local` | Original named volumes, including PostgreSQL and credentials |
| `FRAUD_BUSTER_CONTAINER_ROOT` | `/srv/prior` | Original paths inside containers, including the paths in evidence receipts |
| `FRAUD_BUSTER_POSTGRES_NAME` | `prior_catalog` | The original common PostgreSQL database and role name |

Keep the same project flags and Compose files for every command. A command-line `-p` overrides the environment. The original local installer used the same database and role name. These settings do not rename a database, rewrite stored credentials or move any files. Keep the same raw source mounts and use the same seeding mode. For a shared pilot, confirm the database URL in the private secret store still names the correct database and role.

## Validate the upgrade

1. Review the rendered configuration again. Confirm volume names, read-only mounts and paths before starting the stack. Rehearse on an isolated restore first.
2. Follow the [local startup](local-compose.md#start-and-check-readiness) or [shared deployment](deployment.md) instructions. Verify readiness, sign in again, reopen a known case, check a source row and verify a previous export. Obtain fresh signed review tokens. For historical demos, use the [dedicated schema procedure](REAL_DATA_DEMO.md#operator-configuration) or provision a new isolated owner database named `fraud_buster_epic93`.
3. Preserve historical manifests and signed receipts unchanged. Rebuild new analyses against the renamed source tree and current lock file. Verify their inputs and outputs before resuming the queue.

If an existing case is missing or a receipt fails verification, stop the new stack and check the project, mounts and credential store. Restore the verified backup with the previous release if needed. Keep new writes paused until the checks pass.
