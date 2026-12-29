# Fraud Buster documentation

[Five-minute overview](demo/README.md) · [Executive brief](EXECUTIVE_BRIEF.md) · [10-minute case review](https://github.com/tauliang/fraud-buster/pull/94#case-worklist-demo) · [Project overview](../README.md)

## Choose a starting point

| I want to… | Start here |
| --- | --- |
| See the findings and their limits | [Investigation summary](../README.md#what-did-fraud-buster-find) · [Proposed evaluation](EXECUTIVE_BRIEF.md#how-to-decide-whether-to-proceed) |
| Reproduce the G0463 billing increase | [Five-minute video](demo/Fraud-Buster.mp4) · [Four-file setup and shutdown](runbooks/real-data-demo.md) · [Source checks and case export](evidence/real-data-demo-validation.md) |
| Investigate the 11 OIG leads | [Walkthrough of O06 and O03](automation/demo/oig-deep-dive/README.md) · [Evidence for each lead](automation/demo/oig-deep-dive/Acceptance.md) · [Run with a separate exclusion snapshot](automation/oig.md) |
| Work a lead or pick up a review | [Analyst workflow](runbooks/analyst-workflow.md) · [Fictional practice case](runbooks/local-compose.md#follow-a-fictional-lead) |
| Compare 97530 and 97110 | [Fraud Intelligence III walkthrough](playbook/demo/Fraud-Intelligence-III.md) · [Linked timeline](intelligence/WORKSPACE.md) · [Field guide and request checklist](intelligence/BRIEF.md) |
| Check a provider connection | [Network checks](intelligence/CONNECTIONS.md) · [Dated provider evidence](intelligence/PROVIDER.md) · [Separate large-network replay](intelligence/NETWORK.md) |
| Investigate the 97530 episode | [Narrated demo and verification](playbook/demo/97530-Deep-Dive.md) · [Historical intake](deep-dive/SOURCE.md) · [Restricted evidence](deep-dive/REGISTRY.md) · [Independent review](deep-dive/REVIEWS.md) · [Draft exports](deep-dive/REPORTS.md) |
| Review the 97530 billing lead and the proposed investigation | [Six-page memo (PDF)](SIX_PAGER.pdf) · [Editable Word copy](SIX_PAGER.docx) · [Read on GitHub](SIX_PAGER.md) |
| Evaluate the case for a pilot | [Decision and evidence](EXECUTIVE_BRIEF.md) · [Investigator evaluation](runbooks/pilot.md) · [Outstanding acceptance criteria](implementation/1210_ACCEPTANCE.md#remaining-outcome-gates) |
| Verify the Fraud Playbook | [Reproduce the evidence and inspect decisions](playbook/README.md) · [Compare review queues](playbook/REVIEW.md) · [Test cited drafts](playbook/DRAFTS.md) |
| Walk through a case without source files | [Local fictional demo](runbooks/local-compose.md) · [Docker verification](implementation/EPIC19.md) |
| Rehearse the 24 historical cases | [Required private inputs](runbooks/SCREENING_INTAKE.md) · [Setup and walkthrough](runbooks/REAL_DATA_DEMO.md) · [Intake and replay results](implementation/EPIC93.md) |
| Check what a reviewer can see or approve | [Review workflow](design/EPIC93_REVIEW_WORKFLOW.md) · [Independent identities and disclosure](design/INDEPENDENT_REVIEW_AUTHORITY.md) |
| Trace a screening result | [HHS source manifest](evidence/hhs-source-manifest.json) · [Initial data review](evidence/hhs-initial-review.md) · [Recorded investigation](investigations/tryharder/README.md) |
| Assess models and networks | [Investigation protocol](design/TRYHARDER_INVESTIGATION.md) · [Campaign runbook](runbooks/tryharder-investigation.md) · [Measured limits](implementation/1210_ACCEPTANCE.md#current-full-data-attempt) |

## Reviewing the six-page memo

The [decision memo](SIX_PAGER.md) follows the [Six Pager Memo guide](https://www.sixpagermemo.com/blog/how-to-write-a-six-pager) and [narrative template](https://www.sixpagermemo.com/blog/amazon-six-pager-template). It opens with the 2018–2023 Medicaid findings and proposes a 30-day review of the 97530 lead. The review would trace the loss of servicing identifiers and establish which claims and treatment records investigators can examine. The PDF fixes the pagination. The Word copy supports comments.

Before a decision meeting, ask an investigator, a data steward and a clinical reviewer to challenge the assumptions. Revise the memo, share it with the sponsor and affected teams several days ahead, and resolve factual questions in the text. Keep case details out of repository comments.

Allow 15–20 minutes of quiet reading. Discuss who can trace the original submissions, what would establish whether the services occurred and what the team can complete in the proposed 40 hours. Record the sponsor’s decision, rationale, owner and next review date.

## Build and operate

The React workspace calls a FastAPI service. PostgreSQL holds application state. Dagster, DuckDB, Parquet and dbt support batch processing. See the [architecture](architecture/ARCHITECTURE.md), [data pipelines](architecture/DATA_PIPELINES.md), [detection and analyst review](architecture/DETECTION_AND_REVIEW.md) and [tool decisions](architecture/OPEN_SOURCE_TOOLS.md).

- [Python setup](implementation/LOCAL_DEVELOPMENT.md) · [Browser setup](../web/README.md) · [Automated checks](https://github.com/tauliang/fraud-buster/actions/workflows/ci.yml)
- [Shared deployment and recovery](runbooks/deployment.md) · [Analysis dispatcher](runbooks/shared-analysis.md) · [Deployment configuration](../deploy/compose.yaml)
- [Monetary analysis](runbooks/monetary.md) · [Model evaluation](runbooks/models.md) · [Provider linkage](runbooks/linkage.md)
- [Detailed designs](design/README.md) · [19 implementation iterations and subsequent work](plan/README.md) · [Initial investigation plan](evidence/INVESTIGATION_PLAN.md)

Designs describe intended behavior. Dated verification reports record what ran and what remains open. Keep raw data, private recordings, review packets and runtime artifacts outside the checkout. The manifest’s `local_path` values refer to the original external workspace.

## Exception-driven investigations

The [historical walkthrough and pilot scorecard](automation/demo/README.md) cover the paired 97530 and 97110 investigation. The [OIG replay](automation/demo/oig-deep-dive/README.md) and [G0463 demo](demo/README.md) use different inputs and selection rules. Analysts can follow the [case workflow](runbooks/analyst-workflow.md). Operators can [configure an approved publication channel](automation/surveillance.md) and [route work to eligible people](automation/routing.md). Supervisors can review the [metric definitions and disclosure rules](automation/151-metrics.md).
