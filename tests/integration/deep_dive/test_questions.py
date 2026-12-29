from datetime import date
import pytest
from fraud_buster.deep_dive.questions import change, initial, guard_close, summary
from fraud_buster.contracts.errors import IdempotencyConflict
from fraud_buster.deep_dive.source import SCOPE

def finding(**overrides):
    return dict(question_id="identifiers",owner="r1",due_date="2026-12-01",
                status="blocked",hypothesis="File conversion",rationale="Awaiting log",contrary="") | overrides


def test_separate_questions_and_version_lock(dive):
    c, path = dive["client"], dive["path"]
    body=dict(action="question",parameters=finding(),version=1)
    assert c.post(path,json=body,headers={"Authorization":"Bearer "+dive["token"](sub="r2",data_scopes=[SCOPE])}).status_code==403
    updated=c.post(path,json=body).json()
    assert updated["investigation"]["questions"]["identifiers"]["owner"]=="r1"
    assert updated["investigation"]["questions"]["volume"]["status"]=="open"
    assert c.post(path,json=body).status_code==412
    assert c.get("/v1/cases").json()["items"][0]["deep_summary"]["identifiers"]["status"]=="blocked"
    assert c.post(path.replace("deep-dive","events"),json=dict(command_id="close",reason="verified",expected_version=2,
        type="close",parameters=dict(disposition="no_issue"))).status_code==409
    for action,params in [("milestone",{}),("approve",dict(date="2100-12-01")),("question",finding(status="explained")),
                          ("question",finding(citation="absent")),("question",finding(hypothesis="invented")),("bad",{})]:
        assert c.post(path,json=dict(action=action,parameters=params,version=2)).status_code==400
    assert c.post(path,json=dict(action="approve",parameters={"date":"2026-01-01"},version=2)).status_code==200
    state=c.post(path,json=dict(action="milestone",parameters=dict(day=10,actual_minutes=8,done=True),version=3)).json()
    assert state["investigation"]["milestones"][0]["due"]=="2026-01-11"
    assert state["investigation"]["milestones"][0]["done"]
    assert c.post(path,json=dict(action="milestone",parameters=dict(day=11,actual_minutes=8,done=True),version=4)).status_code==400
    assert c.get(path.replace("deep-dive","events")).json()["items"][-1]["type"]=="investigation"


def test_resolving_one_question_never_clears_both():
    state=initial("analyst")
    change(state,"question",finding(status="data_defect",citation="r"),date.today(),{"identifiers":["r"]})
    with pytest.raises(IdempotencyConflict):
        guard_close(dict(deep_summary=summary(state)),"data_defect")
    state["questions"]["volume"]["status"]="explained"
    guard_close(dict(deep_summary=summary(state)),"data_defect")
    with pytest.raises(IdempotencyConflict):
        guard_close(dict(deep_summary=summary(state)),"no_issue")
