# Run a Try Harder investigation

Use Python 3.12 with the repository's frozen application environment and optional model lock. Install optional packages additively (`uv pip install --require-hashes -r requirements/models.lock`); syncing only the optional lock removes required application packages. The locked model versions are sklearn 1.7.2 and NetworkX 3.6.

Keep original data, references, scratch, models and evidence outside Git. The execution envelope is a JSON object with exactly `config` and `settings`. Config follows `config/investigations/tryharder.v1.json`; replace `transform_commit` with the actual clean code commit, pin every actual source/reference hash, and set the as-of date. Settings requires canonical, existing, disjoint `raw_root`, `build_root`, `artifact_root` directories and an optional `reference_root`. Do not invent or silently substitute missing sources or reference mappings.

```sh
fraud-scout investigate --config /absolute/external/campaign.json
fraud-scout investigate --config /absolute/external/campaign.json --resume PROTOCOL_OR_CAMPAIGN_ID
```

The existing `build --input-manifest` command is unchanged. Dagster can load `fraud_scout.pipelines.investigation_definitions:defs`, with resource `investigation.config.config_file` pointing to the same envelope. The asset graph records qualified population → references/features → scores/similarity/communities → assessments/evaluation → packages → campaign. Run keys derive from the complete configuration.

One campaign holds the build-root advisory file lock. Closed stage checkpoints retain manifest/config identities and artifact hashes. Resume verifies source bytes and every retained artifact; changed source/reference/config/seed/commit starts a different run and invalidates descendant work. Corrupt checkpoints fail rather than becoming empty success. Source-only reuse across reference/code changes is available through `protocol.adopt_population`; it verifies the old protocol, actual raw bytes, unchanged source-transform code and original execution lineage. It cannot adopt changed curation semantics. Keep old protocol and qualification manifests for this operation.

The default analytical limits are four threads, 2 GiB DuckDB memory, 20 GiB spill, 8 GiB process RSS and a four-hour per-engine deadline. Qualification and feature stages record measured RSS and elapsed time. Features partition by service-family hash to preserve histories and global family edge statistics. Graph budgets apply to complete declared neighborhoods; exceeding them blocks the stage. A failed or blocked campaign is not a clean investigation result.

Read `payload.findings` in the returned campaign manifest. Processing can finish with `identification_goal_achieved=false`. Real evidence and review gaps remain visible; unreviewed observations do not become negatives. The current research model stays in shadow until independent evaluation is sufficient. Historical detection, unseen-entity performance and pre-pandemic sensitivity are not established by synthetic tests.

Publication is explicit: call `publication.publish_clusters` with the verified package manifest, catalog connection, channel and expected generation. It atomically registers immutable snapshots/dependencies before switching the channel. Apply migrations through 011 before using the cluster APIs. Authorized principals need both billing and servicing scopes for the whole `hcpcs` / `Medicaid` / `tryharder` dossier; partial access denies the dossier. The UI's Clusters tab shows observed edges separately from descriptive similarity and opens pinned cluster cases, including cases without deterministic signal IDs.

Use existing case commands for review, second review and exports. `record_cluster_assessment` records member, mechanism, applicable facts, original source-row IDs, benign checks and reviewer disposition. The server validates membership, source applicability and pinned fact IDs. `cases.cluster_cases.attest_cluster_reviews` signs actual authenticated case events for reassessment; configure `FRAUD_SCOUT_REVIEW_PRIVATE_KEY` on the issuer and the matching `FRAUD_SCOUT_REVIEW_PUBLIC_KEY` on assessment workers. These are operator-controlled Ed25519 PEM keys, never request fields or repository files. Missing keys/reviews leave assessments provisional. Signing does not invent a second reviewer or establish fraud.

Do not automatically close evidence-dependent acceptance criteria, send a referral, label a provider fraudulent, or claim model accuracy from a completed pipeline. Retain old case snapshots and export bases after rescoring. Completed catalog artifacts remain retained; staging collection recognizes investigation and case dependencies.

A review-enabled execution envelope may also contain `reviews`, with `communities` mapping immutable community IDs to signed token objects and `evaluation` containing its signed campaign-review token. Review input hashes select new assessment/evaluation/package/campaign checkpoints; unchanged population, feature and score checkpoints are reused. Later reviewer/member decisions supersede earlier decisions. Reassessment creates new snapshots and never rewrites pinned cases.

Execution verifies actual runtime source files and adapter/model/application locks against `transform_commit` before reading checkpoints. An old checked-in template commit or edited implementation fails verification; prepare a fresh external envelope from a clean committed implementation. The package currently requires its Git checkout for this verification.

Publication performs full source reconciliation. Authorized interactive reads check the immutable dossier identity and descriptor metadata, plus hashes for small scoped evidence files; they do not rescan the entire source population. The API reports this verification boundary. Run full dossier verification explicitly for a source-integrity audit. A bounded interactive read is not a new full-population audit.


### Review-workload availability

Evaluation metrics include `review_availability` with explicit unavailable provider/family/month selections. A selected isolated or unseeded provider may lack a community dossier; this is an unavailable review, not evidence of benign activity. `selected_workload_evidence_unavailable` keeps promotion in shadow mode. Signed campaign reviews are derived from authorized case events and bound to the frozen selection hash. Every disposition, including benign and unresolved, must reference source rows from the selected month. Historical rows remain available as context but cannot complete the selected-month review by themselves.
