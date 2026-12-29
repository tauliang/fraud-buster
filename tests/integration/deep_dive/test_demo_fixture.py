"""Check the recording fixture without starting a network listener or reading HHS data."""

import json

import pytest

from deep_fixtures.demo import seed_demo
from fraud_buster.api.auth import principal
from fraud_buster.cases.service import get_case
from fraud_buster.deep_dive.handoffs import trace_handoffs
from fraud_buster.deep_dive.payments import reconcile
from fraud_buster.deep_dive.registry import approved
from fraud_buster.deep_dive.source import SCOPE
from fraud_buster.deep_dive.volume import analyze
from tests.integration.browser.deep_demo import _historical, _recording_filter


@pytest.mark.parametrize("scenario", ["exception", "split"])
def test_simulations_preserve_sources_and_release_a_late_correction(api_env, tmp_path, scenario):
    env = api_env
    settings = env["app"].state.settings
    settings["provider_source_roots"] = ["prior-demo"]
    case = seed_demo(env, tmp_path, scenario)
    assert settings["provider_source_roots"][0] == "prior-demo"
    assert case["assignee"] == "fictional-analyst"
    reviewer = principal(dict(sub="r1", roles=["reviewer"], data_scopes=[SCOPE]))
    clock = settings["dive_clock"]

    def available():
        items = approved(settings, reviewer, case["case_id"], "synthetic", clock())
        return {(r.source_type, r.version): r for r in items.values()}

    start = available()
    assert not approved(settings, reviewer, case["case_id"], "historical", clock())
    from fraud_buster.deep_dive import paired_review, provider_context
    audit = start["audit", "v1"]
    context = provider_context.timeline(
        reviewer, case["case_id"], "synthetic", cutoff=clock().date(), records=[audit]
    )
    result = paired_review.review(["97530", "97110"], [audit], "synthetic")
    if scenario == "split":
        assert context["comparisons"][0]["interpretation"] == "increased_activity"
        assert context["events"][0]["kind"] == "reactivation"
        assert [row["restored_ids"] for row in result["codes"]] == [2439, 2876]
        assert all(row["line_change"] == 0 for row in result["codes"])
    else:
        assert context["status"] == "unavailable"
        assert result["codes"][1]["possible_duplicates"] == 1
    first, replay = (start["handoff", version] for version in ("v1", "v2"))
    before = trace_handoffs(first.payload, first.edition().evidence_id)
    after = trace_handoffs(replay.payload, replay.edition().evidence_id, before)
    assert sum(m["replay"]["usable"] for m in after["months"][6:]) == 2439
    ledger = start["claims", "v1"].payload
    analysis = analyze(ledger, start["growth", "v1"].payload)
    assert bool(analysis["duplicates"]) == (scenario == "exception")
    if scenario == "split":
        assert analysis["months"][6]["explanation"] == "line_splitting_supported"
    else:
        assert start["notes", "v1"].payload["records"]

    client = env["client"]
    advance = "/__test__/deep/advance/"
    assert client.post(advance + "0").status_code == 400
    assert client.post(advance + "1", headers={"Origin": "https://test.invalid"}).status_code == 403
    assert client.post(advance + "90").json()["elapsed_days"] == 90
    assert available() == start
    assert client.post(advance + "1").json()["elapsed_days"] == 91
    if scenario == "exception":
        current = available()["claims", "v2"]
        assert current.supersedes == "v1"
        assert reconcile(current.payload)["lines"][0]["net_paid_cents"] == 6000
        assert reconcile(ledger)["lines"][0]["net_paid_cents"] == 8000
    else:
        assert start == available()
    # The clock changes only what the exercise operator can supply.
    assert get_case(env["db"], case["case_id"], reviewer) == case


def test_simulation_cannot_be_used_as_historical_input(dive, tmp_path, monkeypatch):
    case = get_case(dive["db"], dive["id"], dive["actor"])
    private = tmp_path / "episode.json"
    private.write_text(json.dumps(case["provider_refs"][0]["bundle"]))
    private.chmod(0o600)
    monkeypatch.setenv("HHS_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("FRAUD_BUSTER_DEMO_ARTIFACT_ROOT", str(dive["settings"]["artifact_root"]))
    with pytest.raises(ValueError, match="pinned publisher"):
        _historical(dive, private)
    private.chmod(0o644)
    with pytest.raises(ValueError, match="private operator"):
        _historical(dive, private)


def test_recording_filter_keeps_aggregates_and_hides_source_drilldown(dive):
    _recording_filter(dive["app"])
    client = dive["client"]
    path = dive["path"].removesuffix("/deep-dive")
    case = client.get(path).json()
    pin = case["provider_refs"][0]
    assert pin["subject"]["npi"] == "Masked"
    assert "row_group" not in json.dumps(case)
    dossier = client.get("/v1/provider-dossiers/" + pin["dossier_id"]).json()
    assert dossier["source_cells"] == [] and dossier["source_preview_truncated"]
    assert client.get(dive["path"]).json()["source"]["months"][5]["source_cells"] == 3
    assert client.post(path + "/events", json={}).status_code == 403
    assert client.get("/v1/exports/example/download").status_code == 403
    assert client.get(dive["path"] + "/exports/example/record").status_code == 403
