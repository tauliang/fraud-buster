"""Build the comparison once at authorized intake. HTTP reads use the immutable result."""

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fraud_buster.cases.provider_cases import _authorize_bundle
from fraud_buster.contracts.errors import IntegrityFailure, StaleVersion
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.deep_dive import (
    code_history,
    related_codes,
    code_comparison,
    provider_context,
    paired_brief,
    source,
)


def _digest(payload):
    return canonical_id("dive_comparison_v1", payload)


def publish(connection, actor, settings, bundle):
    """Use only registered material. Derive companions before reading peer results."""
    _authorize_bundle(actor, bundle, settings)
    source.exhibit(bundle)
    with connection.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT payload FROM provider_dossier WHERE bundle_id=%s",
            (bundle["bundle_id"],),
        )
        row = cur.fetchone()
        if not row or row["payload"] != bundle:
            raise IntegrityFailure("Register the original dossier first")
    history = code_history.load_history(bundle)
    pairs = []
    for result in related_codes.discover(history, bundle["rule"]):
        anchor, other = history["anchor"], result["companion"]
        series = []
        for code in (anchor, other):
            months = history["codes"][code]
            attribution = result["attribution"][code]
            series.append(
                dict(
                    code=code,
                    months=months,
                    median=result["growth"][code]["baseline_median"],
                    pattern=attribution["pattern"],
                    recovery=attribution["first_recovery"],
                )
            )
        pairs.append(
            dict(
                episode=result["episode_id"],
                series=series,
                comparison=code_comparison.compare(bundle, history, other),
                locators={c: history["locators"][c] for c in (anchor, other)},
            )
        )
    payload = dict(
        bundle_id=bundle["bundle_id"],
        history_id=history["history_id"],
        rule_hash=bundle["rule"]["rule_hash"],
        pairs=pairs,
    )
    digest = _digest(payload)
    with connection.transaction(), connection.cursor() as cur:
        cur.execute(
            """INSERT INTO dive_comparison(bundle_id,digest,payload)
                       VALUES (%s,%s,%s) ON CONFLICT (bundle_id,digest) DO NOTHING""",
            (bundle["bundle_id"], digest, Jsonb(payload)),
        )
    return digest


def load(cur, bundle, state):
    """Never silently substitute a newer comparison for a linked historical decision."""
    pin = state.get("related", {}).get("digest")
    key = bundle["bundle_id"]
    cur.execute(
        """SELECT digest,payload FROM dive_comparison
                   WHERE bundle_id=%s ORDER BY edition DESC LIMIT 1""",
        (key,),
    )
    head = cur.fetchone()
    row = head
    if pin and (not head or pin != head["digest"]):
        cur.execute(
            "SELECT digest,payload FROM dive_comparison WHERE bundle_id=%s AND digest=%s",
            (key, pin),
        )
        row = cur.fetchone()
    if not row and not pin:
        return None
    if (
        not row
        or row["payload"]["bundle_id"] != key
        or _digest(row["payload"]) != row["digest"]
    ):
        raise IntegrityFailure("Invalid comparison pin")
    return dict(digest=row["digest"], latest=head["digest"], **row["payload"])


def select_pair(data, episode):
    if data:
        for pair in data["pairs"]:
            if pair["episode"] == episode:
                return pair
    raise StaleVersion("Reload the comparison before linking a code")


def link(state, data, params):
    if (
        set(params) != {"digest", "episode"}
        or not data
        or params["digest"] != data["latest"]
    ):
        raise StaleVersion("Reload the comparison before linking a code")
    select_pair(data, params["episode"])
    if state.get("related") == params:
        return False
    state["related"] = params
    return True


def project(data, state, context, now):
    if not data:
        return None
    link = state.get("related")
    if link:
        selected = select_pair(data, link["episode"])
    refs = [
        context["catalog"][h["evidence_id"]]
        for request in state["requests"]
        for h in request["history"]
        if h["source_type"] == "audit"
    ]
    provider = provider_context.timeline(
        context["person"],
        context["case"]["case_id"],
        context["proof"]["classification"],
        cutoff=now.date(),
        records=refs,
    )
    return dict(
        digest=data["digest"],
        latest=data["latest"],
        superseded=data["latest"] != data["digest"],
        linked=link["episode"] if link else None,
        provider=provider,
        brief=paired_brief.assemble(selected, provider, refs, state, context["proof"])
        if link
        else None,
        pairs=[
            {k: p[k] for k in ("episode", "series", "comparison")}
            for p in data["pairs"]
        ],
    )


def coordinates(connection, case_id, actor, episode, code, month, settings):
    """Resolve row coordinates in the protected operator process only, under the case lock."""
    from fraud_buster.api.auth import principal
    from fraud_buster.cases.service import get_case
    from fraud_buster.deep_dive.routes import origin
    from fraud_buster.deep_dive.workspace import operate

    with connection.transaction(), connection.cursor(row_factory=dict_row) as cur:
        view = operate(connection, case_id, principal(actor), settings)
        related = view.get("related")
        if not related or related["linked"] != episode or related["superseded"]:
            from fraud_buster.contracts.errors import Forbidden

            raise Forbidden("A current, authorized comparison is required")
        bundle = origin(get_case(connection, case_id, actor, lock=True))
        _authorize_bundle(actor, bundle, settings)
        data = load(cur, bundle, {"related": related})
        if data["latest"] != related["digest"]:
            raise StaleVersion("Comparison has changed")
        pair = select_pair(data, episode)
        try:
            return pair["locators"][code][month]
        except KeyError:
            raise ValueError("Code or month is outside the linked episode") from None
