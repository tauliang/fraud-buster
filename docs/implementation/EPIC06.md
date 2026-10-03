# Epic 06 implementation record

Branch `feat/epic06` starts at `4c9d290`, after Epic 05 merged.

## Story 06.1: qualified monthly count model

The count model consumes a verified complete typed-facts artifact, pinned quality ledger and capability decision. It recomputes both from the original normalized cohort before aggregation. Context fingerprints bind source/assessment/decision identities, revisions, references, transform, policy/configuration, dependency lock and runtime. HCPCS billing scope is preserved.

Actual dbt models build qualified cells and monthly features in a private DuckDB database, then check source identities and required fields. Released lines are summed across servicing NPIs; beneficiary counts are never aggregated. Missing months remain absent. Every feature retains complete contributing locators, its aggregation expression hash, snapshot/role/program/cohort key and the full source exclusion populations in a separate immutable lineage artifact.

R02 aggregation basis: fictional 2018 January cells with 12 and 18 lines produce 30 lines and 2 cells; February returns no feature. One ordinary invalid-count row remains excluded with its locator. Synthetic suppression policy is explicit and does not qualify live sources.

Focused command: `python -m pytest tests/integration/features/test_monthly.py --cov=fiscal_sentry.features --cov-report=term-missing --cov-fail-under=80 -q` — **9 passed, 87.56% branch-aware feature coverage**. Initial RED was the missing feature module. Strict-context fixture ordering was corrected to match canonical set ordering before GREEN.

Supporting strict schemas and dbt wheel resources are included with this story. The bounded materialization contract from Epic 05 remains; larger cohorts require measured capacity or out-of-core qualification. The existing clean dedicated checkout is reused.

Full predecessor suite before Story 06.1 commit: **350 passed, 91.02% branch-aware coverage**.

Story 06.1 pushed commit: `f397b4f`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37086108223).

## Story 06.2: Dagster assets with private build ownership

`build_assets` materializes real Dagster foundation/count assets. A root-level nonblocking admission lock enforces the initial one-build pilot. Each run/attempt has a separate private directory, permanent owner/input identity and writer lock. Each private dbt database also has a writer lock. Four initial threads and explicit memory/spill/time ceilings are passed to dbt/DuckDB. A different owner or changed input/configuration cannot reuse an attempt; use a new attempt/run. A missing owner marker fences output publication.

Execution receipts store complete validated asset manifests and deterministic receipt identities. Matching retries verify pinned source and output artifacts before reuse. Failed/blocked builds have no completed assets or invented zero features. Unexpected programmer errors propagate. The CLI `fiscal-sentry build --input-manifest PATH` consumes a JSON envelope containing `inputs` and `context`. Dagster definitions are loadable and their configured resource claims the same private ownership before execution.

P02 execution basis/O02: synthetic January fixture materializes count and lineage artifacts, a retry returns the exact receipt, and a new configuration/run gets a new fingerprint/asset version. Contract failure blocks the count graph, while unresolved money leaves qualified counts available. Lost sources, corrupt receipts, missing output evidence, failed storage and competing/stale owners fail visibly. Source-loss-on-retry, missing-owner-before-publication, initial admission and normalized/raw NPI mismatch regressions each reproduced RED and then passed GREEN. A test was corrected after inspecting Dagster's direct propagation of programmer errors.

Focused suite: **29 passed, 91.03% branch-aware coverage across the feature, pipeline, ownership and CLI modules**. Each new module exceeds 80%. Shared synthetic fixtures moved to the integration conftest; the dbt executor was extracted without changing monthly aggregation semantics.

Private completion does not activate a catalog snapshot or channel. This local POSIX implementation requires a catalog fencing coordinator before distributed workers. Larger cohorts retain Epic 05's explicit materialization bound.

Final Story 06.2 verification: **371 tests passed, 91.30% branch-aware full-package coverage**; each new module exceeds 80%. Serialized policy timestamps round-trip through strict JSON-mode validation (RED→GREEN). The packaged wheel successfully executed real Dagster/dbt models and a verified retry outside the source checkout.

Story 06.2 pushed commit: `2a565de`; [Linux CI passed](https://github.com/tauliang/fiscal-sentry/actions/runs/37087236224).

## Final review

One fresh whole-branch reviewer found two Important issues and no Critical or Minor findings. The configured Dagster definitions now explicitly select the in-process executor, preserving the resource-held local build lock and in-memory IO manager. A real default-configured repository launch reproduced the failure before the fix and passed afterward.

Capability payloads now have a strict versioned schema and identity seal. Missing decision ID, policy hash, policy basis or the entire capability record are expected validation errors; the CLI returns JSON failure and exit code 2. Related malformed quality ledgers are also rejected at the input boundary. All five reviewer regression cases plus the related ledger case failed before their fixes and passed afterward. Genuine programmer defects still propagate.

Final command: `python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q` — **377 passed, 91.36% branch-aware coverage**. Every new module exceeds 80%.

Review rulings: full-source/out-of-core performance remains deferred under the bounded-cohort contract (cost if wrong: measure capacity or implement out-of-core execution before full-source qualification); distributed takeover remains outside local POSIX ownership (cost if wrong: add a catalog fencing coordinator before distributed workers); ready snapshot/channel publication stays in the later publication iteration (cost if wrong: add transactional readiness and activation before serving a published channel).
