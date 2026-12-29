"""Operator-approved simulations for the disposable browser server only."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, Request

from fraud_buster.deep_dive.source import SCOPE
from independent_fixture import authority_settings
from tests.integration.deep_fixtures.clinical import notes
from tests.integration.deep_fixtures.handoffs import handoff_payload
from tests.integration.deep_fixtures.paired import paired_reference
from tests.integration.deep_fixtures.payments import claims, event
from tests.integration.deep_fixtures.registry import reference
from tests.integration.deep_fixtures.source import seed_episode
from tests.integration.deep_fixtures.volume import growth


START = datetime(2026, 12, 20, 12, tzinfo=UTC)


def _records(case_id, scenario):
    def item(name, payload, **metadata):
        return reference(case_id, SCOPE, source_type=name, payer="payer-A", payload=payload, **metadata)

    batch = claims(scenario)
    yield item("handoff", handoff_payload())
    yield item(
        "handoff",
        handoff_payload(corrected=True),
        version="v2",
        supersedes="v1",
        available_at="2026-01-01T00:00:00Z",
        outcome="data_defect",
    )
    audit = paired_reference(case_id, "mapping" if scenario == "split" else "discrepancy")
    if scenario == "split":
        # Only this exercise has an independently supplied dated enrollment event.
        audit["payload"]["provider_context"] = dict(
            contract_version=1, kind="reactivation", source="payer_registry", basis="exact_npi",
            program="Medicaid", role="billing", effective_start="2022-12-01", end_exclusive=None,
            available_on="2022-12-02", comparison=dict(
                code="97530", before=dict(month="2022-11", lines=147),
                after=dict(month="2022-12", lines=569),
            ),
        )
    yield audit
    yield item("claims", batch)
    yield item("growth", growth(scenario))
    if scenario == "exception":
        yield item("notes", notes())
        # The correction changes net payment, invalidating the earlier calculation.
        # Earlier editions and the dependent v1 clinical records remain untouched.
        day = START + timedelta(days=91)
        revised = deepcopy(batch)
        revised.update(source_version="v2", as_of=day.date().isoformat())
        (target,) = [line for line in revised["lines"] if line["line_id"] == "ln_000000000001"]
        target["events"].append(event(5, "corrected", 6000, 3, decided_on=revised["as_of"]))
        yield item("claims", revised, version="v2", supersedes="v1", available_at=day.isoformat())


def seed_demo(env, tmp_path, scenario="exception"):
    """Return a new native case. A test clock exposes later editions without accepting them."""
    if scenario not in ("exception", "split"):
        raise ValueError("Unknown 97530 simulation")
    root = tmp_path / "synthetic-97530"
    root.mkdir(mode=0o700)
    app = env["app"]
    settings = app.state.settings
    if "person_authority" not in settings:
        settings.update(authority_settings(settings, root / "authority.json"))
    actor = dict(sub="fictional-analyst", roles=["analyst"], data_scopes=[SCOPE])
    case = seed_episode(env["db"], actor, settings | dict(provider_source_roots=[root]), related=True)
    registry = root / "registry.json"
    registry.write_text(
        json.dumps(dict(contract_version=1, records=list(_records(case["case_id"], scenario))))
    )
    now = START
    settings.update(
        deep_dive_file=registry,
        dive_clock=lambda: now,
        provider_source_roots=[*settings.get("provider_source_roots", []), root],
    )

    @app.post("/__test__/deep/advance/{days}")
    async def advance(days: int, request: Request):
        nonlocal now
        if request.client.host not in ("127.0.0.1", "testclient") or "origin" in request.headers:
            raise HTTPException(status_code=403)
        if not 1 <= days <= 366:
            raise HTTPException(status_code=400)
        now += timedelta(days=days)
        return dict(classification="synthetic", now=now.isoformat(), elapsed_days=(now - START).days)

    return case
