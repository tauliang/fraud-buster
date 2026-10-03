# Epic 07 implementation record

Branch `feat/epic07` starts at `dfd6cdc`, after Epic 06 merged.

## Story 07.1: registry and configuration resolution

`resolve_rule` returns a detached, sealed R001 descriptor and validated configuration. An explicit implementation commit is required. R001 fixes six baseline months, three scoring months, HCPCS billing scope, the count-history capability, feature contract and missingness behavior. Minimum lines and the positive ratio multiplier are configurable; ratio thresholds use normalized exact decimal strings. Unknown fields, unsupported capabilities/roles/features and invalid thresholds are rejected.

R01 configuration basis: minimum 100 versus 101 changes the configuration hash; equivalent `4` and `4.000` thresholds have the same identity. Tampered resolved records fail validation. Defaults preserve the strict four-times comparison and all-nine-calendar-month requirement. Typed candidate/evaluation contracts keep scope, provenance and unpublished status explicit.

Focused command: `python -m pytest tests/unit/detection/test_registry.py --cov=fiscal_sentry.detection --cov-branch --cov-fail-under=80 -q` — **18 passed, 93.85% branch-aware detection coverage**. Initial RED was the missing detection module.

The dedicated clean checkout is reused. Implementation commits are explicit configuration inputs; a later build-generated implementation manifest can replace that requirement without removing provenance. Different windows or dataset/role scope require a reviewed rule contract.

Full regression command: `python -m pytest --cov=fiscal_sentry --cov-branch --cov-fail-under=80 -q` — **395 passed, 91.48% coverage**.
