from datetime import datetime, UTC, timedelta

import pytest
from deep_fixtures.client import auth, read, post, publish, receive
from deep_fixtures.sampled import sampled
from deep_fixtures.payments import claims
from deep_fixtures.votes import agree

from fraud_buster.contracts.errors import IntegrityFailure
from fraud_buster.deep_dive.reports import redact

DRAFT = dict(action="seek_records",question_id="both",owner="fictional-analyst",
             rationale="Sensitive internal rationale",procedure="")


def test_unresolved_recommendation_and_redaction(dive):
    post(dive,"recommend",DRAFT | dict(action="resolve"),status=400)
    post(dive,"recommend",DRAFT | dict(action="request_correction"),status=400)
    post(dive,"recommend",DRAFT | dict(action="prepare_escalation"),status=400)
    post(dive,"export",{},status=400)
    post(dive,"export",{"source":"invented"},status=400)
    post(dive,"recommend",DRAFT)
    saved = post(dive,"export",{})["reports"]["exports"]
    assert post(dive,"export",{})["reports"]["exports"] == saved
    url = dive["path"]+"/exports/"+saved[0]["digest"]
    get = dive["client"].get
    summary = get(url+"/summary").json()["artifact"]
    assert summary["verified_difference_cents"] is None and summary["unresolved_requests"] == 2
    assert "Sensitive" not in str(summary) and "fictional-analyst" not in str(summary)
    assert get(url+"/record").json()["artifact"]["recommendation"] == DRAFT
    assert get(url+"/record",headers=auth(dive,"r2")).status_code==403
    assert get(url+"/bad").status_code == 404
    assert get(dive["path"]+"/exports/bad/summary").status_code == 404
    changed = get(url+"/record").json()["artifact"]
    changed["questions"]["volume"]["status"]="private-leak"
    with pytest.raises(IntegrityFailure):
        redact(changed)


def test_disclosure_cutoffs_and_unchanged_earlier_draft(dive):
    settings = dive["app"].state.settings
    start = datetime(2026,12,20,tzinfo=UTC)
    now = start
    settings["dive_clock"] = lambda: now
    sampled(dive,dict(source_type="claims",version="v2",supersedes="v1",payload=claims() | dict(source_version="v2"),
                      available_at=(start+timedelta(days=80)).isoformat()),
            dict(source_type="audit",available_at=(start+timedelta(days=80)).isoformat()))
    agree(dive)
    post(dive,"recommend",DRAFT | dict(action="prepare_escalation",procedure="Exercise procedure"))
    saved = post(dive,"export",{})["reports"]["exports"][0]
    url = dive["path"]+"/exports/"+saved["digest"]+"/record"
    get = dive["client"].get
    old = get(url).json()["artifact"]
    assert saved["summary"]["verified_difference_cents"] == 2000
    assert old["followup"][0]["checkpoints"][0]["status"] == "pending"
    now = start+timedelta(days=90)
    frozen = read(dive)["reports"]["followup"][0]["checkpoints"][0]
    now += timedelta(days=1)
    receipt = receive(dive,"claims","v2")
    assert receipt["reports"]["recommendation"] is None
    assert receipt["reviews"]["totals"]["verified_lines"] == 0
    assert get(url).json()["artifact"] == old
    now = start+timedelta(days=181)
    late = receive(dive,"audit")
    early, later, current = late["reports"]["followup"][0]["checkpoints"]
    assert early == frozen and "claims v1" in early["editions"]
    assert later["corrections"] == 1 and "claims v2" in later["editions"]
    assert "audit v1" not in later["editions"] and "audit v1" in current["editions"]
    publish(dive)
    assert get(url).status_code == 403
