"""Canonical UTF-8 identities. Ordered values retain their order."""

from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import math


def _normalize(value: object, active: set[int]) -> object:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Nonfinite numbers are not canonical JSON")
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Nonfinite decimals are not canonical JSON")
        return format(value, "f")
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            raise ValueError("Timestamps must have an explicit timezone")
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, (dict, list)):
        raise ValueError("Unsupported canonical JSON value")
    marker = id(value)
    if marker in active:
        raise ValueError("Cyclic values are not canonical JSON")
    active.add(marker)
    try:
        if isinstance(value, list):
            return [_normalize(item, active) for item in value]
        if any(not isinstance(key, str) for key in value):
            raise ValueError("Object keys must be strings")
        return {key: _normalize(item, active) for key, item in value.items()}
    finally:
        active.remove(marker)


def canonical_json(value: object) -> bytes:
    """Encode values without nonfinite numbers or implicit type coercion.

    Decimals preserve their stated precision as strings. Dates are ISO strings;
    aware timestamps are normalized to UTC. Callers normalize declared sets.
    """
    try:
        normalized = _normalize(value, set())
        return json.dumps(normalized, sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (RecursionError, UnicodeError) as exc:
        raise ValueError("Value cannot be represented as canonical UTF-8 JSON") from exc


def canonical_id(kind: str, payload: dict[str, object]) -> str:
    """Hash a type-tagged, versioned envelope with its resolved inputs."""
    if not isinstance(kind, str) or not kind.strip() or kind != kind.strip():
        raise ValueError("Identity kind must be a nonempty, trimmed string")
    if not isinstance(payload, dict):
        raise ValueError("Identity payload must be an object")
    envelope = {"contract_version": 1, "kind": kind, "payload": payload}
    return hashlib.sha256(canonical_json(envelope)).hexdigest()


def input_fingerprint(payload: dict[str, object]) -> str:
    """Normalize revision sets; keep feature order and other arrays unchanged.

    The caller supplies all semantic inputs (commit, configuration, policies,
    locks and rule/model versions). Runtime attempt IDs do not belong here.
    """
    if not isinstance(payload, dict):
        raise ValueError("Fingerprint payload must be an object")
    resolved = dict(payload)
    for key in ("revision_ids", "reference_ids"):
        values = payload.get(key, [] if key == "reference_ids" else None)
        if (not isinstance(values, list) or (key == "revision_ids" and not values)
                or any(not isinstance(item, str) or not item.strip() for item in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"{key} must be a distinct list of revision identifiers")
        resolved[key] = sorted(values)
    return canonical_id("input_fingerprint", resolved)
