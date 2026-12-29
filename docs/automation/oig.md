# Run a historical OIG investigation

Use the operator-owned watcher configuration. Set `settings.mode` to `oig`, set
`raw_root` and `reference_root` to **read-only** local directories and point
`output_root` at a separate private POSIX volume (mode 0700). Use a dedicated
administrator service account. Run `python -m fraud_scout.automation.worker`
with the normal watch file and isolated database environment variables. The
Dagster schedule calls the same worker. No download or write access to a
publisher directory is required.

[The approved catalog](../../src/fraud_scout/oig/baseline.json) records the
four publisher editions and the separate reference acquisition date. A
different release requires an approved replacement catalog in settings with
the same fields. Keep operator configuration out of the API. Never update
the pinned regression to get around a mismatch. A later snapshot supports
retrospective review only. Missing claims, waivers, identity and settlement
evidence remain unknown.

The machine response identifies the failed source or stage and reason. Restore
the matching bytes or correct the grant, then redeliver the event. For an
integrity error quarantine the entire private run directory and rerun. Never
edit a checkpoint. Under `output_root/<run_id>` each committed stage has a
result and a checksum inventory. Unpublished temporary directories may be
removed with workers stopped. The completion marker is written last. Restrict
all checkpoints, spill space and backups as sensitive. Stop a job at the
configured deadline (`seconds`, default 3600) or cancel the worker. DuckDB
defaults to four threads and 3500 MB of managed memory. Use container limits
for a hard process cap. A retry validates inputs and completed stages again.

## From counts to a case

Set a stable `settings.cohort` and `settings.classification` (historical or
synthetic). Give the worker analyst and administrator roles and all seven
[program and role grants](../../src/fraud_scout/oig/packet.py) for that cohort.
Analysts need the same read grants. Restrict the PostgreSQL role and output
directory to that deployment. Use `verify_only` for input validation without
case writes. Normal delivery validates grants, runs each check in a separate
DuckDB connection, then publishes packets and case origins in one transaction.
A failed write can be retried against already completed private stages. Routing
uses the existing roster. Without a configured roster the case awaits assignment.

Each packet cites its own source editions and versioned check results. Open the
complete queue first. Positive totals before the preliminary period give a second
view. The narrow view then requires billing involvement, skips three complete
months after listing and requires at least 20 beneficiaries in each cell. Neither
filter establishes clearance. An analyst can record a reasoned priority change
through the case command service. A public line is not a visit or a payment.
No total measures lost money.
