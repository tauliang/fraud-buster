"""Dispatch pure, versioned normalization to the owning source adapter."""
from copy import deepcopy
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.curation import enrollment, hcpcs, ndc, revoked
from fiscal_sentry.curation.common import NormalizationPolicy

SOURCES = {'hcpcs': hcpcs, 'ndc': ndc, 'enrollment': enrollment, 'revoked': revoked}


def normalize_cell(dataset: str, row: dict[str, object], policy: dict[str, object]) -> dict[str, object]:
    if not isinstance(dataset, str) or dataset not in SOURCES:
        raise ValueError('Unknown normalization dataset')
    adapter = SOURCES[dataset]
    if not isinstance(row, dict) or not adapter.REQUIRED <= row.keys():
        raise ValueError('Required logical source fields are missing')
    model = NormalizationPolicy.model_validate(policy)
    original = deepcopy(row)
    result = adapter.normalize(original, model)
    # Original logical fields, scope and physical locators remain recoverable.
    return original | result | {'original': original, 'dataset': dataset,
        'normalization_version': model.version,
        'policy_hash': canonical_id('normalization_policy', model.model_dump())}
