# Pilot qualification

Run qualification from the locked Python environment on the machine that will host builds and reads. Keep generated reports in ignored `pilot-results/` or private operator storage. Set `HHS_DATA_ROOT` to an existing absolute directory outside the checkout. Raw files remain on that disk; the repository stores only publisher metadata and checksums. The CLI also accepts `--raw-root`, which overrides the environment variable. There is no hard-coded or repository-local default.

```sh
.venv/bin/python scripts/qualify_sources.py \
  --raw-root /absolute/path/to/verified/raw \
  --memory-mb 8192 --spill-mb 10240 --timeout-seconds 900 \
  --output pilot-results/full-source.json
```

The script reads the publisher manifest and reviewed adapters, verifies all four byte/hash/row baselines, scans every column twice, and records schemas, source-month ranges, NPI missing/blank/zero/check-digit categories, duplicate grains and amount diagnostics. Repeated visible enrollment/revocation records are descriptive duplicates; omitted publisher keys can explain them. This report does not automatically exclude those rows or declare a qualified payable population.

The first scan starts with an empty DuckDB engine; the second reuses it. OS/storage cache is uncontrolled because the preceding SHA-256 read warms it. Record storage-cold measurements separately on the hosting environment without interfering with other workloads. `process_peak_rss_bytes` is the process's cumulative high-water mark, not a per-stage or DuckDB-only memory reading. Spill bytes at completion are not peak spill. The build benchmark samples process-tree RSS and live scratch bytes instead.

A matching baseline means source integrity and diagnostic coverage were measured. Count-temporal eligibility still needs the existing qualified population ledger and source replay. Monetary and cross-program conclusions stay blocked without their policies. Missingness is never filled with zeros, raw HCPCS/NDC amounts are never added as loss estimates, and identifier structural validity is not historical registry confirmation.

The same `HHS_DATA_ROOT` setting configures the application. For Compose, set `HHS_DATA_ROOT` to that external disk directory; it is mounted read-only at `/srv/fraud_buster/raw` and supplied as `HHS_DATA_ROOT` inside containers. `.env` files, raw trees, common source/export formats and generated qualification reports are ignored by Git and excluded from Docker build contexts.

## Five-user benchmark during a build

Use `scripts/benchmark_pilot.py --config /private/benchmark.json --output pilot-results/benchmark.json`. The operator JSON contains:

- `sources`: the exact pinned source records used by qualification, including absolute paths, hashes, releases and baselines.
- `qualification_settings`: `memory_mb`, `spill_mb`, `threads` (at most four), `timeout_seconds` (at most 14400) and `require_full_sources`.
- `pipeline_command`: an executable and argument list, with no shell interpolation. It must perform the actual baseline pipeline and write `{"completion": <PublicationManifest>}` to the fresh path in environment variable `FRAUD_BUSTER_BENCHMARK_COMPLETION`. A source scan or feature-only command cannot satisfy this contract.
- `lookup_urls`: representative precomputed lead/provider API GET URLs under HTTPS `/v1/`, not health checks; `bearer_token_file`: a private scoped OIDC token file; `reads_per_user`: 1–100.
- `spill_root`: the private build scratch directory whose peak disk use is measured. Keep other workloads out of that directory.

The harness runs five simultaneous readers while the process executes. Every measured read must start and finish during the build. It records lookup p95, build wall time and sampled peak RSS/spill, enforces configured resource/time ceilings, and terminates its own process group on failure. Authentication, inaccessible results, publication verification, missing source hashes or incomplete overlap fail or block acceptance. Reports do not contain bearer tokens, DSNs or command output. Build logs stay in a temporary private directory and are discarded after the run.

The benchmark verifies the closed publication completion and every included signal's original trigger. A ready database publication and its transaction must also be verified during deployment. The existing feature CLI alone does not produce this full completion; shared pipeline wiring remains a prerequisite rather than a fabricated throughput result.

Targets are lookup p95 at most two seconds with five users, and the full baseline pipeline at most four hours. A miss stays `missed`; an unrun benchmark stays `unavailable`. Do not lower the source population or replace heavy evidence/join operations with row counts to obtain a pass.

## Independent investigator review

Select 20–30 leads plus unflagged controls and boundary examples using a written sampling method. Pin every sample's evidence ID, snapshot, source revisions, rules/configuration, authorized program and provider role. Independently collect two reviewers' dispositions (`supported`, `unsupported`, `uncertain`) and positive elapsed review seconds. The reviewers must have distinct identities; do not let one reviewer copy the other's initial decision.

Pass a review object with `session_id`, `independent: true`, and `items` to `review_outcomes`. Each item carries unique `sample_id`, `kind` (`lead`, `control`, `borderline`), a 64-character `evidence_id`, and exactly two `reviews` with `reviewer_id`, `decision`, and `seconds`. Record review sampling, defects, scope coverage and disagreement resolution in the private session record. The helper reports strict consensus support among sampled leads, exact initial agreement and mean time. It cannot verify that a human actually performed a review; operator attestation and retained source evidence remain required. Do not invent investigator results to fill this gate.

For combined acceptance call `qualify_pilot` with the original `sources`, verified `trigger_bundles`, isolated `restore` report, measured `benchmark`, and genuine `review`, plus exactly the matching resource settings. It rereads sources on every call, preserves a stable qualification identity for unchanged inputs/settings, and changes that identity for revisions or budgets. Any absent performance, restore, trigger or reviewer evidence remains in `blockers`. A partial failure cannot produce `qualified`. Review metrics describe this selected sample, not population fraud prevalence, intent or referrals.

Promote the pilot only after hosting/TLS/OIDC activation, full pipeline publication, controlled cold reads, resource targets, genuine review and an operational restore rehearsal are recorded. The synthetic test suite establishes software behavior; it is not that promotion decision.

Acceptance receipts are bound to one closed `publication` manifest. Obtain `acceptance_basis(publication, sources, qualification_settings)` from the locked environment; the benchmark returns this `basis_id` and its validated `completion`. The basis includes the publication and snapshot, pinned source records, transform/dependency/runtime versions, rule/configuration hashes, authorized scope and resource budgets. Reusing receipts after any of these changes leaves acceptance blocked.

Supply the closed `publication` to `qualify_pilot`; its trigger bundles must exactly match `trigger_bundles`. Pass `acceptance_basis_id` to the isolated restore target and retain the returned `basis_id` and actual `restored_snapshot_ids`. Reviewer records carry the same `basis_id` and `snapshot_id`, plus `evidence_artifacts`. Each content-addressed evidence JSON must retain its `sample_id`, `kind`, `snapshot_id`, `publication_manifest_hash` and exact authorized `scope`; its SHA-256 is the item's `evidence_id`. Keep the underlying evidence and operator attestation with these records. Missing or stale receipts cannot satisfy acceptance.
