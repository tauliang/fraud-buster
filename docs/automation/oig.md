# Run a historical OIG investigation

Use the operator-owned watcher configuration. Set `settings.mode` to `oig`, set
`raw_root` and `reference_root` to **read-only** local directories and point
`output_root` at a separate private POSIX volume (mode 0700). Use a dedicated
administrator service account. Run `python -m fraud_buster.automation.worker`
with the normal watch file and isolated database environment variables. The
Dagster schedule calls the same worker. No download or write access to a
publisher directory is required.

[The approved catalog](../../src/fraud_buster/oig/baseline.json) records the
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
[program and role grants](../../src/fraud_buster/oig/packet.py) for that cohort.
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

## One-command historical acceptance

Use a source checkout on a POSIX host with Python 3.12, uv and an unprivileged
account. Put the server installation of PostgreSQL on PATH, including
`postgres`, `pg_ctl` and `initdb`. Unset PGHOSTADDR, PGSERVICE and PGSERVICEFILE.
Install the locked dependencies with `uv sync --locked`. For the browser,
build the local UI with `(cd web && npm ci && npm run build)` under Node 24.
Allocate private spill space and enough memory for DuckDB, Arrow, PostgreSQL
and the operating system. The receipt measures the Python process, excluding
the PostgreSQL server and browser.

Set `HHS_DATA_ROOT` to the four Parquet files' directory and
`OIG_REFERENCE_ROOT` to the directory containing the approved `oig-current.csv`.
Set `OIG_PRIVATE_OUTPUT` to an empty mode-0700 directory outside the checkout
and both source trees. Do not use a production database or copy a current
download over the historical snapshot. The input names and checksums are
in the [catalog](../../src/fraud_buster/oig/baseline.json).

```sh
uv run --locked --no-sync python -m fraud_buster.oig.replay \
  --raw-root "$HHS_DATA_ROOT" --reference-root "$OIG_REFERENCE_ROOT" \
  --output-root "$OIG_PRIVATE_OUTPUT" --serve
```

Omit `--serve` for batch acceptance. The command replays two clean runs,
interrupts a third after the source screen and resumes it. It checks every
physical row against a second scan. It also recomputes the ordinary growth
rule once and compares keys, minimum scoring lines and twice the baseline
median with the archived digest. Each pass creates a temporary PostgreSQL
cluster on a local socket and publishes the same results concurrently. An
unauthorized worker must stop before preparing any data. A drift or integrity
failure blocks the receipt.

After success, `receipt.json` contains aggregate timings and stable evidence
digests. Treat the rest of the directory as private. Keep backups of the
entire directory, the approved source editions, dependency lock and matching
source revision together. Restore a trusted backup to a new private location.
To repeat only the local presentation, run

```sh
uv run --locked --no-sync python -m fraud_buster.oig.replay \
  --output-root "$OIG_PRIVATE_OUTPUT" --serve-only
```

This checks the first run's inventory and analytical code, then builds a
fresh disposable database from its packets. It does not reread the raw
releases. Stop with Ctrl+C. Restarting discards demo assignments. For a
new validation, choose an empty output directory. A source correction
requires a separately reviewed edition, including new regression evidence.
Never reset a shared case database to run this test.

## Analyst walkthrough

Open the [loopback workspace](http://127.0.0.1:8096) on a trusted single-user
machine. Choose **Use configured local identity** and **OIG**. Anyone with
local access can act as the demo investigator, so never forward this port.
**Replay approved event** repeats publication only. Verify that all 11
cases are reused. The server grants no external submission capability.

1. Start with **All leads**. Open O06 and inspect October D0120 under
   **Source rows**. Compare its count ratio with September's 23/12 cell.
   **Comparisons** shows the matched panels and a smaller reporting control.
2. In O03, compare the listing and status dates, missing service roles and
   ordinary utilization. Use **Timeline** to examine all published and
   unseen months. **Narrow** excludes all seven preliminary months. Reset
   with **All leads** to return to the unresolved account question.
3. Inspect **Records request** and its selection reasons. **Take review**
   assigns responsibility. **Review case** opens triage, priority changes
   with rationale, independent opinions and readiness controls. A local
   test identity cannot serve as two independent reviewers.
4. In an authorized deployment, follow [the protected evidence guide](oig-receipts.md)
   for route editing and corrections. **Masked summary** checks the current
   grant again and excludes source ordinals and protected records.

The audit checks all 11 packets. See the [acceptance index](demo/oig-deep-dive/Acceptance.md)
for evidence, limitations and executable tests.
