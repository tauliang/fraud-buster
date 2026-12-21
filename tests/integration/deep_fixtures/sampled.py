from deep_fixtures.client import publish, receive, post
from deep_fixtures.payments import claims
from deep_fixtures.volume import growth
from deep_fixtures.clinical import notes

DRAW = dict(seed="demo-97530", per_month=2, high_units=4)
LINE = "ln_000000000001"


def sampled(env, *extra):
    publish(env, dict(source_type="claims",payload=claims()),
            dict(source_type="growth",payload=growth()), dict(source_type="notes",payload=notes()), *extra)
    receive(env,"claims")
    receive(env,"growth")
    post(env,"sample", DRAW)
    receive(env,"notes")
    return post(env,"assess",dict(line_id=LINE))
