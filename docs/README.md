# Fiscal Sentry documentation

Start with the [software architecture](architecture/ARCHITECTURE.md), then use the [detailed design specifications](design/README.md) for module contracts and acceptance criteria.

- [Implementation plans](plan/README.md): 18 iterations from source foundation to a qualified analyst pilot and conditional extensions.
- [Data pipelines](architecture/DATA_PIPELINES.md): ingestion, quality gates, lineage, retries, publication and backfills.
- [Detection and analyst review](architecture/DETECTION_AND_REVIEW.md): rules, model prerequisites, evidence and case workflow.
- [Open source tools](architecture/OPEN_SOURCE_TOOLS.md): recommended stack and alternatives.
- [Initial HHS data review](evidence/hhs-initial-review.md): source coverage and observed quality limitations.
- [Investigation plan](evidence/INVESTIGATION_PLAN.md): hypotheses, analysis prerequisites and review approach.
- [Source manifest](evidence/hhs-source-manifest.json): pinned release URLs, sizes and verified hashes.

These documents describe a proposed application. Source datasets and runtime artifacts remain outside Git. The source manifest’s relative `local_path` values refer to the original HHS data workspace, not files bundled in this repository.
