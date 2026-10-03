from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib

import pytest

from fiscal_sentry.contracts.identity import canonical_id, canonical_json, input_fingerprint


def test_canonical_identity():
    assert canonical_id("config", {"b": 2, "a": 1}) == canonical_id("config", {"a": 1, "b": 2})
    assert canonical_id("config", {"a": 1}) != canonical_id("revision", {"a": 1})
    # Independently specified wire envelope, including the identity contract version.
    wire = b'{"contract_version":1,"kind":"config","payload":{"a":1,"b":2}}'
    assert canonical_id("config", {"b": 2, "a": 1}) == hashlib.sha256(wire).hexdigest()


def test_ordered_arrays_are_not_sets():
    assert canonical_id("config", {"items": [1, 2]}) != canonical_id("config", {"items": [2, 1]})


def test_dates_decimals_and_explicit_null():
    value = {"date": date(2020, 1, 2), "at": datetime(2020, 1, 2, 3, tzinfo=timezone(timedelta(hours=3))),
             "money": Decimal("1.20"), "unknown": None, "label": "雪"}
    assert canonical_json(value) == '{"at":"2020-01-02T00:00:00Z","date":"2020-01-02","label":"雪","money":"1.20","unknown":null}'.encode()


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), Decimal("NaN"),
                                Decimal("Infinity"), object(), {1, 2}, (1, 2), datetime(2020, 1, 1), {1: "value"}])
def test_invalid_or_missing_input(bad):
    with pytest.raises(ValueError):
        canonical_id("config", {"nested": [bad]})


@pytest.mark.parametrize("kind,payload", [("", {}), (" ", {}), (1, {}), ("config", [])])
def test_invalid_identity_envelope(kind, payload):
    with pytest.raises(ValueError):
        canonical_id(kind, payload)


def test_cycles_are_rejected():
    cyclic = []
    cyclic.append(cyclic)
    with pytest.raises(ValueError):
        canonical_id("config", {"cycle": cyclic})


def test_scope_and_provenance():
    base = {"dataset": "hcpcs", "role": "billing", "program": "Medicaid", "revision": "one"}
    for field, change in [("dataset", "ndc"), ("role", "servicing"), ("program", "Medicare"), ("revision", "two")]:
        assert canonical_id("feature", base) != canonical_id("feature", base | {field: change})


def test_fingerprint_sorts_revision_sets_without_mutation():
    context = {"revision_ids": ["b", "a"], "reference_ids": ["z", "y"],
               "transform_commit": "abc", "config_hash": "first", "feature_order": ["b", "a"]}
    reordered = context | {"revision_ids": ["a", "b"], "reference_ids": ["y", "z"]}
    assert input_fingerprint(context) == input_fingerprint(reordered)
    assert context["revision_ids"] == ["b", "a"]
    assert input_fingerprint(context) != input_fingerprint(context | {"config_hash": "second"})
    assert input_fingerprint(context) != input_fingerprint(context | {"feature_order": ["a", "b"]})


@pytest.mark.parametrize("bad", [{}, {"revision_ids": []}, {"revision_ids": ["x", "x"]},
                                {"revision_ids": [1]}, {"revision_ids": ["x"], "reference_ids": "bad"}])
def test_fingerprint_rejects_ambiguous_sets(bad):
    with pytest.raises(ValueError):
        input_fingerprint(bad)
