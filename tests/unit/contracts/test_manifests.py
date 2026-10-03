from copy import deepcopy
import pytest

from fiscal_sentry.contracts.manifests import validate_manifest


def test_manifest_is_detached_and_preserves_provenance(asset_manifest):
    result = validate_manifest(asset_manifest)
    assert result == asset_manifest
    asset_manifest["outputs"][0]["rows"] = 99
    assert result["outputs"][0]["rows"] == 2


@pytest.mark.parametrize("key", ["contract_version", "asset_name", "asset_version", "run_id", "inputs", "outputs", "checks", "state"])
def test_missing_contract_field(asset_manifest, key):
    del asset_manifest[key]
    with pytest.raises(ValueError):
        validate_manifest(asset_manifest)


@pytest.mark.parametrize("field,value", [("sha256", "wrong"), ("bytes", -1), ("rows", True),
                                        ("uri", ""), ("schema_version", ""), ("partition_bounds", [])])
def test_invalid_output_metadata(asset_manifest, field, value):
    asset_manifest["outputs"][0][field] = value
    with pytest.raises(ValueError):
        validate_manifest(asset_manifest)


@pytest.mark.parametrize("field,value", [("contract_version", True), ("contract_version", 2), ("run_id", "invalid"),
                                        ("asset_name", ""), ("asset_version", ""), ("state", "unknown"),
                                        ("inputs", []), ("outputs", []), ("checks", [])])
def test_invalid_manifest_contract(asset_manifest, field, value):
    asset_manifest[field] = value
    with pytest.raises(ValueError):
        validate_manifest(asset_manifest)


@pytest.mark.parametrize("outcome", ["failed", "not_evaluated"])
def test_complete_requires_passed_checks(asset_manifest, outcome):
    asset_manifest["checks"][0]["outcome"] = outcome
    with pytest.raises(ValueError):
        validate_manifest(asset_manifest)
    asset_manifest["state"] = "failed"
    assert validate_manifest(asset_manifest)["state"] == "failed"


def test_partial_build_is_not_complete(asset_manifest):
    asset_manifest.update(state="building", outputs=[], checks=[])
    assert validate_manifest(asset_manifest)["state"] == "building"


@pytest.mark.parametrize("section,record", [("inputs", {"revision_id": "x"}),
                                          ("checks", {"name": "check", "outcome": "made_up"}),
                                          ("checks", {"name": "", "outcome": "passed"}),
                                          ("outputs", "bad")])
def test_malformed_records(asset_manifest, section, record):
    asset_manifest[section] = [record]
    with pytest.raises(ValueError):
        validate_manifest(asset_manifest)


@pytest.mark.parametrize("outcome", [[], {}, None, 1])
def test_malformed_check_outcome_is_a_contract_error(asset_manifest, outcome):
    asset_manifest["checks"][0]["outcome"] = outcome
    with pytest.raises(ValueError, match="outcome"):
        validate_manifest(asset_manifest)
