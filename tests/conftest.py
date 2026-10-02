from copy import deepcopy

import pytest


@pytest.fixture
def asset_manifest():
    return deepcopy({
        "contract_version": 1,
        "asset_name": "typed_source_cells",
        "asset_version": "1",
        "run_id": "8bc7d052-8299-4ed7-b242-c819137af834",
        "inputs": [{"revision_id": "fixture-revision", "sha256": "a" * 64}],
        "outputs": [{"uri": "file:///fixture/facts.parquet", "sha256": "b" * 64,
                     "bytes": 128, "rows": 2, "schema_version": "1",
                     "partition_bounds": {"start": "2018-01", "end": "2018-01"}}],
        "checks": [{"name": "row_conservation", "outcome": "passed"}],
        "state": "complete",
    })
