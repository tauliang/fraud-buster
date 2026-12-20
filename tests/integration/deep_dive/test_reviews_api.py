from deep_fixtures.client import auth, read, post, receive
from deep_fixtures.sampled import sampled, LINE
from deep_fixtures.votes import opinion, agree, start
from deep_fixtures.payments import claims


def test_disagreement_and_independent_authority(dive):
    sampled(dive)
    post(dive,"review_start",dict(line_id=LINE,reviewers=["r1","alias"],adjudicator="r3"),status=403)
    row = start(dive)
    post(dive,"milestone",{},headers=auth(dive,"r2"),status=403)
    first = post(dive,"review_vote",opinion(row),headers=auth(dive,"r2"))
    assert first["reviews"]["totals"] is None and first["clinical"] is None
    blind = read(dive,auth(dive,"r3"))
    assert not blind["reviews"]["rounds"][0]["opinions"]
    assert "Checked against payer" not in str(blind)
    assert blind["restricted"] and blind["investigation"] is None and blind["volume"] is None
    assert read(dive)["reviews"]["totals"]["verified_difference_cents"] is None
    result = post(dive,"review_vote",opinion(row,amount_check="disputed"),headers=auth(dive,"r3"))
    assert result["reviews"]["totals"]["disputed"] == 1
    assert result["reviews"]["totals"]["verified_difference_cents"] is None
    resolved = post(dive,"review_adjudicate",opinion(row,resolved=True),headers=auth(dive,"r1"))
    assert len(resolved["reviews"]["rounds"][0]["opinions"]) == 2
    assert resolved["reviews"]["totals"]["verified_difference_cents"] == 2000
    evidence = read(dive)["choices"]["volume"][-1]["value"]
    decision = post(dive,"review_decision",dict(question_id="volume",outcome="billing_error",
        rationale="Unit exception",contrary="Care supported",citation=evidence))
    assert decision["investigation"]["questions"]["volume"]["status"] == "concern"
    assert "Unit exception" not in dive["client"].get(dive["path"].replace("deep-dive","events")).text


def test_corrected_claims_retire_previous_amount(dive):
    sampled(dive, dict(source_type="claims",version="v2",supersedes="v1",
                       payload=claims() | dict(source_version="v2")))
    assert agree(dive)["totals"]["verified_difference_cents"] == 2000
    assert receive(dive,"claims")["reviews"]["totals"]["verified_lines"] == 1
    state = receive(dive,"claims","v2")
    assert state["clinical"] is None
    assert state["reviews"]["totals"]["verified_difference_cents"] is None
    assert state["reviews"]["rounds"][0]["prior_difference_cents"] == 2000
