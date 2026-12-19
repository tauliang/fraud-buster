# Fraud Scout documentation

[Executive brief](EXECUTIVE_BRIEF.md) · [10-minute case review](https://github.com/tauliang/fraud-scout/pull/94#case-worklist-demo) · [Project overview](../README.md)

## Choose a starting point

| I want to… | Start here |
| --- | --- |
| Evaluate the case for a pilot | [Decision and evidence](EXECUTIVE_BRIEF.md) · [Investigator evaluation](runbooks/pilot.md) · [Outstanding acceptance criteria](implementation/1210_ACCEPTANCE.md#remaining-outcome-gates) |
| Verify the Fraud Playbook | [Reproduce the evidence and inspect decisions](playbook/README.md) · [Compare review queues](playbook/REVIEW.md) · [Test cited drafts](playbook/DRAFTS.md) |
| Walk through a case without source files | [Local fictional demo](runbooks/local-compose.md) · [Docker verification](implementation/EPIC19.md) |
| Rehearse the 24 historical cases | [Required private inputs](runbooks/SCREENING_INTAKE.md) · [Setup and walkthrough](runbooks/REAL_DATA_DEMO.md) · [Intake and replay results](implementation/EPIC93.md) |
| Check what a reviewer can see or approve | [Review workflow](design/EPIC93_REVIEW_WORKFLOW.md) · [Independent identities and disclosure](design/INDEPENDENT_REVIEW_AUTHORITY.md) |
| Trace a screening result | [HHS source manifest](evidence/hhs-source-manifest.json) · [Initial data review](evidence/hhs-initial-review.md) · [Recorded investigation](investigations/tryharder/README.md) |
| Assess models and networks | [Investigation protocol](design/TRYHARDER_INVESTIGATION.md) · [Campaign runbook](runbooks/tryharder-investigation.md) · [Measured limits](implementation/1210_ACCEPTANCE.md#current-full-data-attempt) |

## Build and operate

The React workspace calls a FastAPI service. PostgreSQL holds application state. Dagster, DuckDB, Parquet and dbt support batch processing. See the [architecture](architecture/ARCHITECTURE.md), [data pipelines](architecture/DATA_PIPELINES.md), [detection and analyst review](architecture/DETECTION_AND_REVIEW.md) and [tool decisions](architecture/OPEN_SOURCE_TOOLS.md).

- [Python setup](implementation/LOCAL_DEVELOPMENT.md) · [Browser setup](../web/README.md) · [Automated checks](https://github.com/tauliang/fraud-scout/actions/workflows/ci.yml)
- [Shared deployment and recovery](runbooks/deployment.md) · [Analysis dispatcher](runbooks/shared-analysis.md) · [Deployment configuration](../deploy/compose.yaml)
- [Monetary analysis](runbooks/monetary.md) · [Model evaluation](runbooks/models.md) · [Provider linkage](runbooks/linkage.md)
- [Detailed designs](design/README.md) · [19 implementation iterations and subsequent work](plan/README.md) · [Initial investigation plan](evidence/INVESTIGATION_PLAN.md)

Designs describe intended behavior. Dated verification reports record what ran and what remains open. Keep source data, recordings, review packets and runtime artifacts outside the checkout. The manifest’s `local_path` values refer to the original external workspace.
