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

Story 03.2 and final review are pending. No source data is stored in Git.
