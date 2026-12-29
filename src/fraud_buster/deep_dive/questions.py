"""Two separately cited findings, with a sponsor clock independent of disclosure dates."""
from datetime import date, timedelta
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from fraud_buster.contracts.errors import IdempotencyConflict

QUESTIONS = {
    "identifiers": [
        ("File conversion", "Compare incoming IDs with layouts, rejected rows and conversion logs."),
        ("Source omission", "Check what the original submitter captured for each clinician."),
    ],
    "volume": [
        ("Changed billing units", "Compare the dated unit rule, units and distinct service dates."),
        ("Staff or patient growth", "Check rosters, enrollment, patient counts and consolidation dates."),
        ("Duplicate billing", "Match service dates, modifiers and final payment chains."),
        ("Excess units", "Compare units with documented minutes and the applicable payer rule."),
        ("Service may not have occurred", "Match dated notes with clinician and scheduling records."),
    ],
}


def initial(owner):
    return dict(approved_on=None, questions={
        key: dict(status="open", owner=owner, due_date=None, hypothesis=checks[0][0],
                  checks=[dict(hypothesis=h, record=r) for h, r in checks],
                  contrary="", rationale="", citation=None)
        for key, checks in QUESTIONS.items()
    }, milestones=[dict(day=d, hours=h, task=t, actual_minutes=0, done=False)
                   for d,h,t in [(10,8,"Verify source"), (20,20,"Trace access"), (30,12,"Recommend action")]])


class Edit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    question_id: Literal["identifiers", "volume"]
    owner: str = Field(min_length=1, max_length=256)
    due_date: str | None = None
    hypothesis: str
    contrary: str = Field(max_length=500)
    rationale: str = Field(min_length=1, max_length=500)
    status: Literal["open","blocked","contested","explained","data_defect","concern"]
    citation: str | None = Field(default=None,max_length=128)


def change(state, action, params, today, citations):
    if action == "approve":
        when = date.fromisoformat(params["date"])
        if set(params) != {"date"} or params["date"] != when.isoformat() or when > today or state["approved_on"]:
            raise ValueError("Approval must be a single recorded past or current date")
        state["approved_on"] = when.isoformat()
        for item in state["milestones"]:
            item["due"] = (when+timedelta(days=item["day"])).isoformat()
    elif action == "milestone":
        item = next((i for i in state["milestones"] if i["day"] == params["day"]), None)
        minutes, done = params["actual_minutes"], params["done"]
        if (set(params) != {"day", "actual_minutes", "done"} or type(params["day"]) is not int
                or not state["approved_on"] or not item or type(minutes) is not int
                or not 0 <= minutes <= 100000 or type(done) is not bool):
            raise ValueError("Invalid milestone")
        item.update(actual_minutes=minutes,done=done)
    elif action == "question":
        edit = Edit.model_validate(params)
        key = edit.question_id
        if edit.hypothesis not in dict(QUESTIONS[key]):
            raise ValueError("Unknown question hypothesis")
        if edit.due_date is not None and date.fromisoformat(edit.due_date).isoformat() != edit.due_date:
            raise ValueError("Use a calendar date")
        if edit.citation and edit.citation not in citations[key]:
            raise ValueError("Evidence does not support this question")
        if edit.status in {"explained","data_defect","concern"} and not edit.citation:
            raise ValueError("Cite evidence for this finding")
        state["questions"][key].update(edit.model_dump(exclude={"question_id"}))
    else:
        raise ValueError("Unknown investigation action")


def summary(state):
    return {key:{k:q[k] for k in ("owner","status","due_date")} for key,q in state["questions"].items()}


def guard_close(case, disposition):
    summary = case.get("deep_summary", {})
    if not case.get("deep_verified", True) or set(summary)!=set(QUESTIONS) or any(
        q["status"] not in {"explained","data_defect"} or
        (disposition=="no_issue" and q["status"]!="explained")
        for q in summary.values()
    ):
        raise IdempotencyConflict("The two investigation questions still require review")
