# Epic 07 implementation record

Branch `feat/epic07` starts at `dfd6cdc`, after Epic 06 merged.

## Story 07.1: registry and configuration resolution

`resolve_rule` returns a detached, sealed R001 descriptor and validated configuration. An explicit implementation commit is required. R001 fixes six baseline months, three scoring months, HCPCS billing scope, the count-history capability, feature contract and missingness behavior. Minimum lines and the positive ratio multiplier are configurable; ratio thresholds use normalized exact decimal strings. Unknown fields, unsupported capabilities/roles/features and invalid thresholds are rejected.

R01 configuration basis: minimum 100 versus 101 changes the configuration hash; equivalent `4` and `4.000` thresholds have the same identity. Tampered resolved records fail validation. Defaults preserve the strict four-times comparison and all-nine-calendar-month requirement. Typed candidate/evaluation contracts keep scope, provenance and unpublished status explicit.

Focused command: `python -m pytest tests/unit/detection/test_registry.py --cov=fiscal_sentry.detection --cov-branch --cov-fail-under=80 -q` — **18 passed, 93.85% branch-aware detection coverage**. Initial RED was the missing detection module.

The dedicated clean checkout is reused. Implementation commits are explicit configuration inputs; a later build-generated implementation manifest can replace that requirement without removing provenance. Different windows or dataset/role scope require a reviewed rule contract.

Full regression command: `python -m pytest --cov=fiscal_sentry --cov-branch --cov-fail-under=80 -q` — **395 passed, 91.48% coverage**.

## Story 07.2: exact nine-month evaluator

`evaluate_growth` uses calendar windows and exact fractions. R01/R02/R03 fixtures verify the strict 100/101 boundary, missing observations, zero and half-integer medians, integers above float precision, and informational annual comparisons with no hidden veto. Fixed decimal half-up displays never control triggers.

`evaluate_rule_snapshot` revalidates pinned manifests, run inputs, capability decisions, artifact bytes, feature grains and complete selected-row lineage. The real dbt synthetic fixture has ten months: eight not-evaluable units and two triggers conserved across ten enumerated units. Both signals share a stable lead family; exact ratio ordering puts October first. Repeat execution is identical. A changed implementation version changes evaluation/signal identities while retaining the family. Corrupt snapshots fail visibly with unknown counts and no partial candidates. A blocked capability likewise has unknown counts.

Initial RED: evaluator modules absent; seasonality assertion subsequently failed with missing exhibit, then passed after adding observed prior-year counts. Focused detection suite: **47 passed, 95.09% branch-aware coverage** (batch 92%, growth 97%). Full regression before the final seasonality exhibit: **423 passed, 91.86% coverage**. Final branch verification will include the added exhibit.

Candidates contain complete window feature references, physical row-set hashes, qualification coverage and preliminary-month disclosures. They remain unpublished; evidence packaging, publication and full-source qualification are later iteration gates.

## Independent review and final verification

The fresh whole-branch review found one Important issue: clean and blocked batch results omitted readable scope/input provenance. The new `BatchEvaluation`/`BatchProvenance` envelope records rule/configuration, feature snapshot/manifest, capability/ledger, policies and feature semantic inputs. Validated blocked results have stable identities and unknown counts. `test_clean_and_blocked_records_retain_scoped_versioned_provenance` failed with a missing provenance field, then passed after the fix. No Critical, Minor or declined-to-judge findings were reported.

Post-fix detection suite: **48 passed, 95.11% branch-aware coverage**. Both story commits passed GitHub CI before the final review fix.

## Implementation decisions

1. Reuse the clean dedicated checkout on the requested branch, following the established epic workflow. If unsuitable, move to an isolated worktree.
2. Require explicit implementation-commit provenance and bind it in rule identity. A build-generated implementation manifest could replace that configuration input while retaining the pin.
3. Fix R001's six/three windows, billing/HCPCS/count capability and missingness; use exact decimal-string thresholds. Other windows or scope require a reviewed rule contract.
4. Enumerate each observed subject/code across observed snapshot coverage, retain absent months as not evaluable, and bind the complete feature manifest/capability/quality lineage in context. If authoritative release coverage differs, add a source coverage manifest and migrate the enumeration contract.

Final full command: `python -m pytest --cov=fiscal_sentry --cov-branch --cov-report=term-missing --cov-fail-under=80 -q` — **425 passed in 58.86s, 91.91% branch-aware coverage**. `uv pip check` — **103 packages compatible**. Final review regression and all predecessor checks pass. No live source qualification or published signal is claimed.
