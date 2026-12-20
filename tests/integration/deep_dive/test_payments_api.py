import json
from deep_fixtures.client import publish, read, receive
from deep_fixtures.payments import claims


def test_claims_are_minimized_and_replacements_not_added(dive):
    publish(dive, dict(source_type="claims", payload=claims()))
    assert read(dive)["payments"] is None
    result = receive(dive, "claims")
    first = next(row for row in result["payments"]["lines"] if row["line_id"].endswith("000001"))
    assert first["net_paid_cents"] == 8000 and first["adjustment_cents"] == -10000
    assert first["submissions"] == 2
    assert "protected-" not in json.dumps(result)
    assert "protected-" not in str(dive["db"].execute("SELECT payload FROM dive_revision").fetchall())


def test_malformed_ledger_never_links(dive):
    publish(dive, dict(source_type="claims", payload={"private":"protected-canary"}))
    assert "protected-canary" not in str(receive(dive,"claims",status=400))
    assert not read(dive)["evidence"]["requests"][1]["history"]
