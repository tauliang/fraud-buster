from deep_fixtures.client import publish, read, receive
from deep_fixtures.handoffs import handoff_payload


def test_replay_preserves_billing_question(dive):
    publish(dive, dict(payload=handoff_payload()),
            dict(payload=handoff_payload(True), version="v2", supersedes="v1"))
    public = read(dive)
    assert public["handoffs"] is None
    assert len(public["evidence"]["catalog"]) == 1
    assert public["evidence"]["requests"][0]["payer"] is None
    original = receive(dive, "handoff")["handoffs"]
    assert original["after"] is None and original["first_loss"]["stage"] == "conversion"
    current = receive(dive, "handoff", "v2")
    corrected = current["handoffs"]
    assert corrected["prior_evidence_id"] == original["evidence_id"]
    assert corrected["before"] == original["before"]
    assert corrected["restored_ids"] == corrected["residual_lines"] == 2439
    assert corrected["line_change"] == 0
    assert current["investigation"]["questions"]["volume"]["status"] == "open"
    assert read(dive)["handoffs"] == corrected
