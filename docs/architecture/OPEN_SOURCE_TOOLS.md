# Open source tool decisions for Fiscal Sentry

Reviewed October 2, 2026 against the maintainers' repositories and documentation. The recommendation is to reuse established infrastructure and detection libraries while building the HHS-specific eligibility logic, evidence contracts, and review workflow. General-purpose anomaly libraries do not supply the program context required to establish fraud.

## Recommended foundation

| Project | Role in Fiscal Sentry | Reason for selection | Integration limit |
|---|---|---|---|
| [DuckDB](https://github.com/duckdb/duckdb) | Parquet scanning, joins, features and snapshot databases | Extends the already working local analysis approach | Build-private writers; immutable published reader snapshots |
| [Dagster](https://github.com/dagster-io/dagster) | Asset graph, execution, run history and backfills | Fits release-driven data assets and explicit dependencies | Use open-source self-hosted services; keep application cases outside its execution database |
| [dbt Core Python v1](https://github.com/dbt-labs/dbt/tree/1.latest) and [dbt-duckdb](https://github.com/duckdb/dbt-duckdb) | SQL model dependencies, tests and transformation documentation | Makes curated facts and feature derivations reviewable as SQL | Lock an adapter-compatible Python v1 release set; do not assume the current upstream main branch is that runtime |
| [PostgreSQL](https://www.postgresql.org/docs/current/tutorial-transactions.html) | Metadata, run requests, candidate indexes, cases and review events | Transactional operational state is distinct from bulk analytical facts | Keep source-cell tables in Parquet; publish compact serving records |
| [FastAPI](https://github.com/fastapi/fastapi) | Typed HTTP interface for analyst workflows | Python interface connects to pipeline and analysis modules | Long scans are background jobs; authorize access and bound all queries |
| [React](https://github.com/react/react) | Analyst application | Dedicated views can couple evidence, coverage and review decisions | Read source populations and permissions from the API rather than inferring them in the browser |

These are capability choices, not a validated dependency lock. Implementation should resolve compatible releases, record package and container digests, and run an integration fixture before selecting production versions. The prior HHS workspace used DuckDB 1.4.4; upgrades must be tested rather than silently changing the reference baseline.

## Detection and investigation extensions

| Project | Use | Adoption stage | Why it is conditional |
|---|---|---|---|
| [PyOD](https://github.com/yzhao062/pyod) | Compare established anomaly detectors over qualified features | After deterministic rules and reviewed examples | A detector score is not a fraud probability; a wider model catalog does not fix poor source semantics |
| [scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html) | Baseline Isolation Forest, preprocessing and reproducible evaluation | Model experiments | Use a time-separated evaluation and pinned transforms; fit on feature tables rather than every source cell |
| [NetworkX](https://networkx.org/documentation/stable/) | Provider-role concentration and selected graph neighborhoods | Relationship analysis | Avoid a Python object graph of the full claim corpus; aggregate edges in SQL first |
| [Cytoscape.js](https://github.com/cytoscape/cytoscape.js) | Interactive relationship exhibits | Analyst UI extension | Label observed relationships accurately and cap graph size |
| [Splink](https://moj-analytical-services.github.io/splink/) | Probabilistic linkage for enriched provider or organization references | After names, addresses and other attributes are available | Current spending facts mostly expose NPIs; Splink cannot invent absent identifiers. Review uncertain matches. |

Splink is particularly relevant to public-sector data integration: its documentation lists government and health-system uses. That is a reason to evaluate its linkage approach, not evidence that it can identify wrongdoing in these HHS releases. Use exact NPI matching before probabilistic methods. [Splink documentation](https://moj-analytical-services.github.io/splink/)

## Alternatives evaluated

| Project or approach | Useful role | Decision |
|---|---|---|
| [Apache Superset](https://superset.apache.org/docs/using-superset/exploring-data/) | SQL exploration and dashboards over approved marts | Optional analyst BI tool. It does not replace assignments, dispositions, evidence freezing and case audit logic. |
| [Great Expectations](https://github.com/fivetran/great_expectations) | Explicit expectation suites and validation reports | Optional if quality suites outgrow dbt tests and Python checks; avoid duplicating the same check logic in two engines. |
| [Apache Airflow](https://github.com/apache/airflow) or [Prefect](https://github.com/PrefectHQ/prefect) | General pipeline execution | Valid organizational alternatives; adopt one orchestrator rather than combining them with Dagster. Dagster is the default asset-oriented design. |
| Spark with a cataloged lakehouse | Larger transformations and parallel jobs | Reconsider only after data growth or benchmarked batch limits justify its overhead. |
| Graph database | Shared graph querying and traversal | Defer until SQL edge tables and bounded graphs fail an identified analyst requirement. |
| Separate model registry and feature store services | Many models, teams or online serving | Defer. Immutable model/feature artifacts plus PostgreSQL metadata cover the first batch pilot. |

Superset supports interactive SQL and visual exploration; a general BI interface is a complement to the proposed case application. [Superset documentation](https://superset.apache.org/docs/using-superset/exploring-data/)

## Build the domain logic

Fiscal Sentry needs its own source contracts, identifier-role handling, suppression and coverage logic, temporal program reconciliation, payment-semantics gates, rule definitions, evidence manifests, review states, and evaluation records. These are where HHS-specific interpretation matters.

Keep optional model and linkage dependencies behind interfaces. Do not import the full model stack into ingestion workers. Use one quality-result schema regardless of whether a check is SQL or Python, and one signal schema for rules, statistical models, and analyst-proposed hypotheses.

Source projects can change repository names, package APIs, and runtime support. Links above were reviewed for this design; select and archive the specific upstream release metadata when implementing the lockfile.
