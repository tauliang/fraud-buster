# Epic 06 implementation record

Branch `feat/epic06` starts at `4c9d290`, after Epic 05 merged.

## Story 06.1: qualified monthly count model

The count model consumes a verified complete typed-facts artifact, pinned quality ledger and capability decision. It recomputes both from the original normalized cohort before aggregation. Context fingerprints bind source/assessment/decision identities, revisions, references, transform, policy/configuration, dependency lock and runtime. HCPCS billing scope is preserved.

Actual dbt models build qualified cells and monthly features in a private DuckDB database, then check source identities and required fields. Released lines are summed across servicing NPIs; beneficiary counts are never aggregated. Missing months remain absent. Every feature retains complete contributing locators, its aggregation expression hash, snapshot/role/program/cohort key and the full source exclusion populations in a separate immutable lineage artifact.

R02 aggregation basis: fictional 2018 January cells with 12 and 18 lines produce 30 lines and 2 cells; February returns no feature. One ordinary invalid-count row remains excluded with its locator. Synthetic suppression policy is explicit and does not qualify live sources.

Focused command: `python -m pytest tests/integration/features/test_monthly.py --cov=fiscal_sentry.features --cov-report=term-missing --cov-fail-under=80 -q` — **9 passed, 87.56% branch-aware feature coverage**. Initial RED was the missing feature module. Strict-context fixture ordering was corrected to match canonical set ordering before GREEN.

Supporting strict schemas and dbt wheel resources are included with this story. The bounded materialization contract from Epic 05 remains; larger cohorts require measured capacity or out-of-core qualification. The existing clean dedicated checkout is reused.

Full predecessor suite before Story 06.1 commit: **350 passed, 91.02% branch-aware coverage**.
