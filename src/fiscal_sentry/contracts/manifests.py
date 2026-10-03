"""Version-one asset manifest validation; publication enforces persistence."""

import json
import re
from uuid import UUID

from fiscal_sentry.contracts.identity import canonical_json

_HASH = re.compile(r"[0-9a-f]{64}\Z")
_REQUIRED = {"contract_version", "asset_name", "asset_version", "run_id", "inputs", "outputs", "checks", "state"}


def _text(record: dict[str, object], key: str) -> str:
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a nonempty string")
    return value


def _records(manifest: dict[str, object], key: str) -> list[dict[str, object]]:
    value = manifest[key]
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"{key} must be a list of objects")
    return value


def _hash(record: dict[str, object]) -> None:
    if not _HASH.fullmatch(_text(record, "sha256")):
        raise ValueError("sha256 must be a lowercase whole-object SHA-256")


def validate_manifest(payload: dict[str, object]) -> dict[str, object]:
    """Return a detached JSON snapshot, never a reference to caller-owned data.

    Version 1 requires resolved input revisions and complete output metadata.
    A complete asset must have outputs and passed checks. Building/failed
    assets retain their partial outputs and explicit check outcomes.
    """
    if not isinstance(payload, dict) or not _REQUIRED <= payload.keys():
        raise ValueError("Missing asset manifest fields")
    if type(payload["contract_version"]) is not int or payload["contract_version"] != 1:
        raise ValueError("Unsupported manifest contract version")
    for key in ("asset_name", "asset_version", "run_id", "state"):
        _text(payload, key)
    try:
        UUID(payload["run_id"])
    except ValueError as exc:
        raise ValueError("run_id must be a UUID") from exc
    if payload["state"] not in {"building", "complete", "failed"}:
        raise ValueError("Unknown asset completion state")
    inputs = _records(payload, "inputs")
    if not inputs:
        raise ValueError("Resolved input revisions are required")
    for item in inputs:
        _text(item, "revision_id")
        _hash(item)
    outputs = _records(payload, "outputs")
    for item in outputs:
        for key in ("uri", "schema_version"):
            _text(item, key)
        _hash(item)
        for key in ("bytes", "rows"):
            if type(item.get(key)) is not int or item[key] < 0:
                raise ValueError(f"Output {key} must be a nonnegative integer")
        if not isinstance(item.get("partition_bounds"), dict):
            raise ValueError("Output partition_bounds must be an object")
    checks = _records(payload, "checks")
    for item in checks:
        _text(item, "name")
        outcome = item.get("outcome")
        if not isinstance(outcome, str) or outcome not in {"passed", "failed", "not_evaluated"}:
            raise ValueError("Unknown check outcome")
    if payload["state"] == "complete" and (
            not outputs or not checks or any(item["outcome"] != "passed" for item in checks)):
        raise ValueError("Complete assets require outputs and passed checks")
    return json.loads(canonical_json(payload))
