import json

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


def test_restart_after_person_binding_change_keeps_private_revision_and_actor(dive):
    sampled(dive)
    old = start(dive)
    first = post(dive, 'review_vote', opinion(old), headers=auth(dive, 'r2'))
    assert first['restricted'] and not first['reviews']['rounds'][0]['opinions']
    path = dive['app'].state.settings['person_authority'].path
    directory = json.loads(path.read_text())
    next(b for b in directory['bindings'] if b['sub'] == 'r3')['revision'] = '2'
    path.write_text(json.dumps(directory))
    stale, = read(dive)['reviews']['rounds']
    assert stale['status'] == 'stale' and stale['can_restart']
    restart = dict(line_id=LINE, reviewers=['r2', 'r3'], adjudicator='r1', replaces_round_id=old['round_id'])
    post(dive, 'review_start', restart, headers=auth(dive, 'r2'), status=403)
    replacement = post(dive, 'review_start', restart)
    prior, current = replacement['reviews']['rounds']
    assert prior['status'] == 'superseded' and prior['opinions'] == []
    assert current['status'] == 'collecting' and current['opinions'] == []
    assert 'Checked against payer' not in str(replacement)
    actor, payload = dive['db'].execute(
        'SELECT actor, payload FROM dive_revision WHERE case_id=%s AND version=%s',
        (dive['id'], replacement['version'])).fetchone()
    assert actor == dive['actor']['sub']
    archived, fresh = payload['reviews']
    assert archived['opinions'][0]['rationale'] == opinion(old)['rationale']
    assert archived['participants'][0]['sub'] == 'r2' and archived['disclosed_at'] is None
    assert fresh['replaces_round_id'] == archived['round_id']
    assert fresh['participants'][1]['fingerprint'] != archived['participants'][1]['fingerprint']
    post(dive, 'review_vote', opinion(old), headers=auth(dive, 'r2'), status=403)
    for sub in ('r2', 'r3'):
        post(dive, 'review_vote', opinion(current, rationale='Fresh independent vote'), headers=auth(dive, sub))
    result = read(dive)
    assert result['reviews']['totals']['verified_difference_cents'] == 2000
    assert 'Checked against payer' not in str(result)
