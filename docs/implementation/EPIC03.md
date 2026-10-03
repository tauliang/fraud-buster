# Epic 03 implementation record

Branch `feat/epic03` starts at `68521be`, after Epic 02 merged to main.

## Story 03.1: local imports and adapter contracts

Four version-1 adapters under `config/adapters` were derived from the actual pinned HHS Parquet footers in the separate data workspace. Spending uses string identifiers, int64 counts and double amounts; enrollment and revocation dates use date32. Each contract records its pinned release/hash, publisher names, logical mappings and supported source dates. Unknown additions block until an adapter explicitly reviews their names and types; accepted reviewed additions are ignored by the mapping.

`import_local` opens sources under an explicit raw root using directory descriptors and no-follow opens. It rechecks whole-object SHA-256 and known byte count, validates the Parquet schema and checks for file mutation during verification. Invalid source contracts raise ValueError; unavailable, corrupt and incompatible sources return explicit unavailable/integrity/contract statuses and cannot register. The source URL must be HTTPS on the exact official source host.

Successful imports retain raw Parquet in place and publish a small content-addressed receipt containing source identity, actual schema and the complete mapping contract. Registration preserves program/role/snapshot context and source dates. Repeated imports reverify raw bytes, reuse the receipt and revision, and append a catalog observation. Raw mounts must remain read-only and retained while referenced. Adapter files are included in built Python wheels.

D03 acceptance: two synthetic rows with one row per group, matching each independently specified HHS schema. Renaming HCPCS_CODE, omitting a field, changing a count type, adding an unreviewed column or providing unreadable Parquet produces `contract_blocked` with `registered=false`. Wrong hashes/sizes produce `integrity_failed`; missing or symlinked files are unavailable. Matching files register without copying or modifying raw bytes. Scope remains Medicaid/billing/pinned in the HCPCS fixture, and source-release dates remain distinct from observation time.

Verification: Python 3.12.14/PostgreSQL 14.23; `python -m pytest tests/integration/ingestion/test_local_import.py --cov=fiscal_sentry.ingestion --cov-branch --cov-fail-under=80 -q`: **26 passed, 90.52% branch-aware ingestion coverage**. Initial RED was an absent module; six additional allowlist tests failed behaviorally before source URL validation was added. The full predecessor suite passed **192 tests**. `uv lock --check --offline` passed.

## Implementation decisions

- Reuse the clean checkout on the requested branch; cost if wrong: move it to an isolated worktree.
- Preserve read-only raw data in place and publish compact import receipts; cost if wrong: revise source retention before dependent artifacts ship.

Story 03.1 pushed commit: `3f7e0cd`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37082170578).

## Story 03.2: bounded transfer and resume

`fetch_source` accepts pinned source metadata, an explicit byte ceiling and a 1–3600 second per-attempt deadline. Production transport uses certificate-verifying HTTPS with no implicit redirects; every redirect target is checked against exact allowed hosts before a request. Reads use at most 1 MiB and socket timeouts follow the remaining deadline. Encoded bodies are rejected so hashes and byte counts describe the original object.

Each source/configuration fingerprint owns a private, descriptor-relative transfer directory and a nonblocking exclusive writer lock. Atomic state files and fsynced JSONL attempt events survive process restarts. Five total attempts retry network failures, 429 and 5xx with two-second exponential backoff, jitter and a sixty-second cap; bounded Retry-After can extend the delay. Permanent failures stop. A terminal failure is retained; an explicit changed source/configuration starts a fresh fingerprint. Cost if operators need another attempt at the same failed input: add a reviewed retry-reset command.

Range requests require a persisted strong ETag. A 206 response must match its ETag, offset, Content-Range total and length. Ignored ranges restart into fresh staging without appending the full body to old bytes. Changed identity or bad ranges retain rejected partials and restart; weak identities cannot authorize resumes. Whole-file SHA-256 and expected size must match before a closed verified staging path is returned. Cached and recovered objects are rehashed before reuse, including after a lost completion acknowledgement.

D02 transfer integrity fixture: `synthetic transfer bytes` is first truncated to seven bytes; the controlled HTTP server then ignores Range and returns the whole object. The result contains exactly the expected bytes and SHA-256. Other fixtures exercise matching ranges, changed ETag, malformed ranges, 429/5xx recovery, permanent 4xx, bounded retry exhaustion, redirect rejection, size/hash failures, configuration changes and corruption after verification. HTTPS/host checks remain active while only the test transport connects to localhost.

Verification: `python -m pytest tests/integration/ingestion/test_downloads.py --cov=fiscal_sentry.ingestion.downloads --cov-branch --cov-fail-under=80 -q`: **30 passed, 84.36% branch-aware download coverage**. Initial RED was an absent module. Additional RED→GREEN regressions fixed transient DNS classification, completed-response socket closure, interrupted staging fsync and lost-acknowledgement recovery. The complete suite passed **222 tests, 91.23% branch-aware coverage**. State/events and all transferred data remain outside Git.

Story 03.2 pushed commit: `f2fe3eb`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37082782735).

## Final review and acceptance

The independent whole-branch review identified one important issue: socket inactivity timeouts allowed slowly delivered HTTP headers to exceed the total attempt deadline. A controlled server sent headers every 0.3 seconds; five one-second attempts took 9.14 seconds before the fix, failing the 6.5-second regression bound. Connection establishment and header receipt now run behind a total deadline. Expiry shuts down the socket and cancels publication. A resolver already running may finish in its daemon worker, but cancellation prevents it from issuing a later request. The same regression passes with all five failures durably recorded as retry exhaustion.

Final verification: `PATH="$PWD/.venv/bin:$PATH" DO_NOT_TRACK=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false .venv/bin/python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q`: **223 passed, 90.81% branch-aware coverage**, including **84.07% for downloads** and **87.91% for the importer**. A wheel built with `uv build --wheel` was extracted into an isolated temporary directory; all four adapters loaded through the packaged importer with their independent expected column counts (7, 7, 10, 12). No review findings remain deferred. Full-source profiles and deployment qualification remain later iterations.
