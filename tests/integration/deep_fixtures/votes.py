from deep_fixtures.sampled import LINE
from deep_fixtures.client import auth, post


def start(env):
    return post(env,"review_start",dict(line_id=LINE,reviewers=["r2","r3"],adjudicator="r1"))["reviews"]["rounds"][-1]


def opinion(row, **changes):
    return dict(round_id=row["round_id"], citations=row["material"]["citations"],
                rationale="Checked against payer decision", active_seconds=140,
                outcome="billing_error", amount_check="verified") | changes


def agree(env):
    row = start(env)
    for sub in ("r2","r3"):
        result = post(env,"review_vote",opinion(row),headers=auth(env,sub))
    return result["reviews"]
