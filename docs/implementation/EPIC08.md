# Epic 08 implementation record

Branch `feat/epic08` starts at `97f518d`, after Epic 07 merged. “Epic 00” in the request is treated as a typo for Epic 08, consistent with the branch name and iteration sequence, after the optional clarification window.

## Story 08.1: recomputable evidence packaging

`package_evidence` checks the candidate against the pinned snapshot, count-input ledger/capability, original Parquet physical rows, reviewed mappings and normalization policy. It independently aggregates original qualified counts and reproduces the exact growth trigger. Raw nonfinite amounts remain original evidence and do not enter count arithmetic.

Every closed payload file is content-addressed. The canonical completion payload excludes its own bundle ID and separately hashed manifest-file artifact. Source, typed-facts, monthly and lineage dependencies are retained. The complete 1,080-row synthetic window retains full physical evidence while the preview is limited to 1,000 rows. Frozen reproduction is independent of private build-directory retention.

E01/E02: the real source → normalization → dbt → R001 fixture reproduces the 2018-09 trigger exactly, retains dataset/program/billing/snapshot context, and rejects changed counts, row-set hashes, mappings, source identities, forged frozen calculations and missing payloads. Identical inputs produce identical bundles.

RED: evidence module absent; a subsequent build-cleanup assertion exposed root validation before relocation and failed before its correction. Focused command `python -m pytest tests/integration/evidence/test_bundles.py --cov=fiscal_sentry.evidence --cov-branch --cov-fail-under=80 -q`: **21 passed, 87.93% branch-aware coverage**. Full suite command `python -m pytest --cov=fiscal_sentry --cov-branch --cov-fail-under=80 -q`: **446 passed, 91.53% coverage**.

The new strict schema module and shared synthetic fixture implement required contracts and are included with this story. No raw or generated data is committed.

## Story 08.2: ready snapshot and compare-and-swap activation

The additive `003_signals_evidence.sql` migration adds evidence, signals, per-snapshot signal membership, compact evaluation records, completion manifests and explicit retention edges. Foreign keys require complete artifacts and matching signal/evidence scope; immutable database triggers reject mutation or deletion of published records. Existing migration 002 is preserved.

`prepare_snapshot` freezes the final completion manifest after checking a closed, read-only DuckDB index. The final snapshot identity binds analysis bytes, feature/evaluation versions and bundle IDs, while candidates retain their original feature snapshot identities. `publish_snapshot` rechecks sources and qualification, registers all complete objects in content order, checks immutable payload collisions, and commits readiness plus optional channel activation atomically. Full unit records remain in hashed artifacts instead of expanding PostgreSQL JSONB.

P01/P02/P03: an injected PostgreSQL failure rolls back the new snapshot, evidence and channel change; retry succeeds with exactly two signals. Repeated publication deduplicates immutable objects. A stale generation leaves a clean new snapshot ready while the old active snapshot and concurrent DuckDB reader remain intact. Correct generation advances the pointer. Racing initial activations produce exactly one winner and two ready snapshots. Changed rule/evidence inputs do not overwrite old signals. Zero-signal snapshots verify original source identity and preserve four source/typed/feature retention references.

RED: publication module absent. Additional clean-source and retention tests then failed because the source identity was not checked and the retention relation did not exist; both passed after sharing the original-source verifier and adding retention edges. Focused evidence/publication command: **46 passed, 89.19% branch-aware coverage**, with publication at 91% and every changed module above 80%.

Full regression command `python -m pytest --cov=fiscal_sentry --cov-branch --cov-fail-under=80 -q`: **471 passed in 70.40s, 91.48% branch-aware coverage**. The evidence story's GitHub CI also passed. Sharing the original-source verifier briefly exposed a missing local row lookup; affected predecessor tests caught it and passed after restoring that lookup.

## Independent review and final verification

The fresh whole-branch review found one Important gap: changed monthly outputs could suppress signals while unchanged original inputs still triggered. Independent reproduction only ran for emitted candidates. `verify_feature_reconciliation` now checks the complete monthly grain set, exact released-line totals, cell counts and contributor assignments against qualified original-backed cells for every assessment. Evidence packaging uses the same check.

`test_original_counts_prevent_resealed_false_clean_result` failed because a resealed false clean snapshot was accepted; `test_feature_contributors_must_match_original_months` failed because swapped contributor months were accepted. Both passed after the shared reconciliation check. Focused post-fix suite: **48 passed, 89.15% branch-aware coverage**. The review reported no Critical, Minor or declined-to-judge items.

## Implementation decisions

1. Reuse the clean dedicated checkout for the requested branch, following the established epic workflow. If unsuitable, move to an isolated worktree.
2. Interpret “epic 00” as Epic 08 after the optional clarification window, matching the branch name, sequence and existing plan. If scope differs, preserve this branch and implement the clarified scope separately.
3. Use migration 003 because 002 already exists. If numbering requirements differ, rename before deployment.
4. Pin original artifacts, reviewed mappings and normalization policies alongside count/batch inputs; use retained artifact directories for reproduction after private scratch cleanup. If portability needs more, add a versioned reproduction runtime without changing frozen semantic inputs.
5. Finalize catalog snapshot IDs from assessment, analysis and bundle identities; preserve provisional feature IDs and immutable signal membership separately. If downstream needs a different identity model, migrate that contract before API adoption.

Final full command `python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q`: **473 passed in 68.53s, 91.44% branch-aware coverage**. `uv pip check`: **103 packages compatible**. Both story commits passed GitHub CI before the final review fix. Synthetic acceptance does not claim full-source live qualification, investigation findings or deployment.
