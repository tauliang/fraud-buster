# Local development

Use Python 3.12.14 and uv 0.12.22. The project supports the Python 3.12 minor series, and `.python-version` pins the runtime used for qualification. Install uv using its documented installation method, then run:

```sh
uv python install 3.12.14
uv sync --locked --python 3.12.14
uv pip check
uv run --locked python -m pytest --cov=fraud_scout --cov-branch --cov-report=term-missing --cov-fail-under=80 -q
```

`uv.lock` records exact versions and distribution hashes for the complete dependency graph. CI installs this lock, including development dependencies, and requires at least 80% branch-aware coverage. GitHub Actions are pinned by commit. `deploy/runtime-image.txt` records the official Python 3.12.14 slim-bookworm image by manifest digest for later container work; CI qualifies the Linux runtime with uv, not a deployment image build.

The integration fixture writes synthetic Parquet, runs a dbt table model inside a Dagster asset, closes the writer and reads the persisted result through DuckDB. It needs no HHS downloads, PostgreSQL server or live network service. Set `DO_NOT_TRACK=1` and `DBT_SEND_ANONYMOUS_USAGE_STATS=false` to disable dependency telemetry while testing.

## Settings

`validate_settings(values)` accepts an explicit string mapping, validates it and returns typed settings. It does not load `.env`, connect to databases, validate tokens or schedule work. `.env.example` lists the supported names. Supply secrets through the environment or secret manager; `database_url` is a Pydantic `SecretStr`, accessed deliberately through `get_secret_value()`.

Required settings are `HHS_DATA_ROOT`, `FRAUD_SCOUT_BUILD_ROOT`, `FRAUD_SCOUT_ARTIFACT_ROOT`, `DATABASE_URL`, `FRAUD_SCOUT_AUTH_MODE`, `FRAUD_SCOUT_ANALYTICS_MEMORY_LIMIT` and `FRAUD_SCOUT_SPILL_LIMIT`.

All three roots must be existing absolute local directories, with no overlap after symlink resolution. Create directories before validation. Object-storage roots will be added with the storage adapter in iteration 15. Memory and spill quantities are positive whole numbers with `KiB`, `MiB` or `GiB` suffixes. Validation requires each budget to leave measured memory/disk headroom at startup; workers will enforce the actual execution budgets in later iterations.

Local mode accepts literal loopback addresses and `localhost`. Shared mode uses `FRAUD_SCOUT_AUTH_MODE=oidc`, with an HTTPS issuer, audience and HTTPS JWKS URL. The later API must validate tokens; the shared deployment must provide TLS. Configuration validation alone does not authenticate requests.

Defaults: four analytics threads, one build, 60-second query timeout, 10,000 result rows and 100 MiB query output. Query settings can lower those ceilings. Catalog polling defaults to disabled with a 604800-second interval; an enabled setting is still configuration, not an active scheduler. OIDC key-cache duration defaults to 3600 seconds and can only be lowered.

Unknown names, nonstring values, missing roots, unsupported modes, nonpositive limits and excessive query/build/cache ceilings fail validation. Errors do not echo database credentials.

## Contract conventions

`canonical_id(kind, payload)` hashes a UTF-8 JSON envelope containing `contract_version=1`, `kind` and `payload`. Keys are sorted; arrays retain order. Finite decimals become strings preserving precision, dates use ISO format and aware timestamps are normalized to UTC. Naive timestamps, nonfinite values, nonstring keys, cycles and unsupported objects are rejected.

`input_fingerprint(payload)` sorts the declared revision/reference sets and rejects duplicates. The caller must supply the complete resolved semantic inputs and exclude runtime attempt IDs. Other arrays, including feature order, remain ordered.

`validate_manifest(payload)` validates a version-one asset manifest and returns a detached JSON snapshot. Complete manifests require resolved inputs, output hashes/counts/schema/partition metadata and passed checks. Building and failed manifests can contain partial outputs or failed/not-evaluated checks. Artifact hashing and durable immutability are enforced by later storage/publication work.

## PostgreSQL integration tests

Install PostgreSQL 14 binaries (`initdb`, `pg_ctl`) on PATH, then run the normal test command. Catalog tests create and stop a private temporary cluster using a Unix socket and apply the migration in an isolated schema per test. If binaries are unavailable, explicitly set `FRAUD_SCOUT_TEST_DATABASE_URL` to a disposable PostgreSQL database. Never point it at a real case database. Missing database prerequisites fail the tests rather than skip them. CI provisions a digest-pinned PostgreSQL 14.23 service.

Apply `migrations/001_catalog.sql` once in a transaction, in the application schema. These are forward migrations, not an idempotent startup script. Schema migration privileges belong to the operator; application writes use the repository interfaces.

Apply `migrations/002_quality_payloads.sql` after 001 for versioned quality artifacts and capability payloads. Integration fixtures apply all migrations in lexical order. Legacy rows are retained, but quality rows without a verified assessment artifact remain unavailable through the new repository reader.

## Local artifact publication

Use closed staging files and an existing absolute publication root. The repository copies staged bytes into root-local scratch before publication, so the atomic operation stays on one filesystem even if build scratch is elsewhere. Published files are read-only content-addressed objects; matching retries verify the old object instead of replacing it. Descriptor-relative no-follow opens protect the publication namespace against symlink escapes. Keep the root under operator control: an administrator can still replace files, and verification detects corruption rather than preventing privileged tampering.

Use `verify_artifact` with pinned, trusted catalog manifests. It returns false for corrupt or unavailable objects. Callers must show an integrity/unavailable outcome, never a clean-result claim. Publication IO errors propagate; a retry can reuse an already-linked, verified object after an interrupted acknowledgement. This storage implementation requires POSIX filesystem operations on Linux/macOS; remote object stores are later work.

## Local HHS imports

Pass one pinned source entry (the shape in `docs/evidence/hhs-source-manifest.json`), validated runtime settings and a PostgreSQL connection to `import_local`. `raw_root` refers to the HHS workspace containing that entry's relative `local_path`; do not prepend `raw` a second time. The importer reads Parquet in place, creates a compact receipt in the publication root and records its verified provenance. Required source columns use the physical types from the four pinned releases. Unknown additions, missing fields and incompatible types block registration. Retain raw mounts read-only while referenced.

Use synthetic fixtures for normal tests. The shared integration conftest now provides the same isolated PostgreSQL schemas to both catalog and ingestion tests. The explicit `adapter_root` override supports reviewed adapter-contract testing; normal installations load bundled contracts. Changing adapter interpretation requires a reviewed version/configuration and fresh downstream work.

## Bounded source transfers

Call `fetch_source` with pinned source metadata and an existing validated `build_root`. Add `max_bytes` when the publisher size is unknown or to specify an explicit larger ceiling; `timeout_seconds` defaults to 60. The default exact host allowlist is the official HHS Azure Blob host. Trusted application settings can provide `source_hosts`; source payloads cannot install a transport or change the allowlist. Tests inject only the transport, sleep and jitter dependencies.

`build_root/transfers/<fingerprint>` contains closed verified staging, partial/rejected files, atomic state and fsynced attempt events. The five-attempt budget persists across restarts; a terminal failure does not silently restart its budget. Changed pinned input or transfer bounds receive a new workspace. Interrupted final acknowledgement can recover an already verified object without downloading again. A busy writer or unavailable local storage raises visibly; it cannot return verified data. Stage outputs still require schema qualification and catalog registration. Retain failed staging under the pipeline's configured retention policy; this iteration does not introduce automatic deletion.

## Original-grain curation

After `import_local` verifies and registers a retained read-only Parquet revision, use `read_located_batches(path, revision_id)` to stream original fields with stable physical locators. Optional `batch_size` ranges from 1 to 1,000,000; changing it does not change source-row identity. Do not filter, sort or deduplicate raw rows before this reader assigns locators.

`normalize_cell(dataset, logical_row, policy)` consumes logical fields from the exact versioned adapter mapping. Dataset is `hcpcs`, `ndc`, `enrollment` or `revoked`. Policy requires `version`; optional fields are `sentinel_dates` (ISO dates), `end_mode` (`unsupported` by default or `inclusive`), `absent_end_open` (false by default) and `currency_assumption`. Source methodology must justify date interpretation before setting an inclusive/open-end policy. Invalid values remain null with flags, originals remain detached and preserved, and amounts stay diagnostics.

`write_typed_facts(path, revision_id, dataset, adapter_dict, policy, artifact_root)` combines reading, mapping and typed output. Supply a reviewed adapter dictionary and an existing absolute publication root. It validates source names/types, conserves rows and publishes a closed immutable Parquet artifact with pinned policy/adapter metadata. The returned artifact manifest and row count can feed later pipeline publication; this function does not activate a snapshot. Normal curation tests use tiny synthetic sources and do not require live HHS processing.

## Quality and capability gates

`build_ledger(rows, capability, policy)` consumes a complete typed cohort with physical locators. Policy includes `version` and `scope` (dataset, program, provider role, revision set and cohort label). Source-reviewed minimum line/beneficiary thresholds and `suppression_basis` are explicit. No threshold is guessed when methodology is absent. The `max_rows` default is 100,000; oversize fails visibly. Use a measured budget for complete cohorts and never split a spending grain across arbitrary chunks when resolving duplicates. Full-source performance qualification remains later work.

Pass `{'ledger': ledger, 'reference_status': 'unknown'}` and a policy with `version` and `expected_scope` to `evaluate_capability`. Reference availability is `known`, `unknown` or `unavailable`. Monetary decisions additionally require a complete trusted reviewer approval and an explicit aware `as_of` run timestamp. Analyst filters cannot provide those records. Returned decisions preserve coverage and unresolved populations.

`record_quality_results(connection, snapshot_id, ledger, decision, artifact_root)` publishes the complete source-issue artifact and registers immutable results for the referenced existing snapshot and revisions. Matching retries reuse IDs. `read_quality_issues(connection, quality_id)` returns a verified artifact reference or an unavailable status; it does not emit anomaly candidates or fraud findings.

## Qualified count builds

Run `uv run --locked fraud-scout build --input-manifest /absolute/path/to/build.json`. The JSON envelope has exactly `inputs` and `context`. Inputs contain `contract_version: 1`, the complete typed-facts `facts` artifact manifest, `quality_policy`, `ledger`, `capability` and nonempty `foundation_checks`. Start with the pinned typed facts from curation and the count assessment from Epic 05; the build independently revalidates them. Synthetic fixtures document this envelope without embedding live data.

Context follows the resolved run contract and additionally names `artifact_root`, `snapshot_id` and sorted `input_ids` (facts SHA, ledger ID, decision ID). Compute `fingerprint` using `input_fingerprint` over revision/reference IDs, transform commit, policy/configuration hashes, dependency-lock hash, runtime and input IDs; `snapshot_id` matches that fingerprint. Runtime roots must already exist as absolute nonsymlink directories. Use UUID run/owner identifiers and a positive attempt. Resource limits specify `threads` (initial 4, at most 4), `memory_mb` (at least 64), `spill_mb` and `timeout_seconds`.

The command writes one JSON result to stdout and exits 0 only for complete execution; blocked/failed results exit 2. It creates private run/attempt scratch and an execution receipt under the build root, and publishes content-addressed monthly/lineage artifacts. Different inputs/configuration or owners cannot overwrite an attempt. Change the attempt/run explicitly. A root-level lock limits the initial pilot to one active build; independent attempts retain separate directories. Run the same envelope to retry, with evidence reverified before reuse.

For Dagster, load `fraud_scout.pipelines.definitions:defs` and configure the `bundle` resource with `input_manifest` pointing to the same envelope. Its resource claims ownership before materialization. Neither entry point activates a snapshot/channel; later publication handles catalog readiness. Full-source performance and live qualification remain separate gates.

Configured Dagster definitions explicitly use the in-process executor so their in-memory IO manager and resource-held ownership lock cover the complete graph. Capability payloads are strictly validated and sealed before execution; malformed nested inputs produce expected validation failures.
