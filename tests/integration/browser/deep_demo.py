"""Disposable recording server. Run explicitly with pytest, never against a shared database.

Set FRAUD_BUSTER_DEMO_PORT for a second isolated process. Synthetic mode uses
seed_demo, optionally with DEEP_SCENARIO=split. A historical recording requires
a private FRAUD_BUSTER_DEMO_BUNDLE from open_episode and two independently supplied
canonical directories, HHS_DATA_ROOT and FRAUD_BUSTER_DEMO_ARTIFACT_ROOT.
"""

import json
import os
from pathlib import Path

import pytest
import uvicorn
from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fraud_buster.cases.provider_cases import create_provider_case, register_provider_dossier
from fraud_buster.deep_dive import comparison
from fraud_buster.deep_dive.source import SCOPE, exhibit
from tests.integration.independent_fixture import authority_settings


def _historical(env, filename):
    """Trust mounts from deployment settings only. Never print the dossier on failure."""
    path = Path(filename)
    if (
        path.resolve(strict=True) != path
        or not path.is_file()
        or path.stat().st_uid != os.getuid()
        or path.stat().st_mode & 0o077
        or path.stat().st_size > 2 * 1024**2
    ):
        raise ValueError("Expected a private operator bundle")
    raw = Path(os.environ["HHS_DATA_ROOT"])
    store = Path(os.environ["FRAUD_BUSTER_DEMO_ARTIFACT_ROOT"])
    if any(p.resolve(strict=True) != p or not p.is_dir() for p in (raw, store)):
        raise ValueError("Use canonical source and artifact roots")
    settings = dict(artifact_root=store, provider_source_roots=[raw])
    db, actor = env["db"], env["actor"]
    bundle = json.loads(path.read_bytes())
    with db.transaction():
        register_provider_dossier(db, actor, bundle, settings)
        if exhibit(bundle)["classification"] != "historical":
            raise ValueError("Historical mode requires the pinned publisher release")
        comparison.publish(db, actor, settings, bundle)
        return create_provider_case(
            db,
            actor,
            "recording",
            dict(
                dossier_id=bundle["dossier_id"],
                title="97530 · HHS Medicaid · Historical review",
            ),
        )


def _masked(obj):
    """Omit the raw drill-down while retaining the live aggregate exhibit."""
    if isinstance(obj, list):
        return [_masked(item) for item in obj]
    if not isinstance(obj, dict):
        return obj
    result = {}
    for key, value in obj.items():
        if key in {"npi", "billing_npi", "servicing_npi", "excluded_subject"}:
            result[key] = "Masked"
        elif key == "source_cells" and isinstance(value, list):
            result[key] = []
        elif key == "source_preview_truncated":
            result[key] = True
        elif key == "episode" and isinstance(value, dict):
            # The generic growth accordion requires raw coordinates for every window.
            result[key] = dict(version=2, windows=[])
        elif key not in {
            "row_map",
            "manifest_artifact",
            "physical_ordinal",
            "row_group",
            "row_in_group",
            "source_row_id",
            "first_row",
        }:
            result[key] = _masked(value)
    return result


def _recording_filter(app):
    @app.middleware("http")
    async def private_view(request: Request, call_next):
        path = request.url.path
        if "/deep-dive/exports/" in path and not path.endswith("/summary"):
            return Response(status_code=403)
        if path.startswith("/v1/exports/") or (
            request.method != "GET" and "/deep-dive" not in path and path != "/__test__/shutdown"
        ):
            return Response(status_code=403)
        response = await call_next(request)
        if path.startswith("/__test__/"):
            return response
        if response.headers.get("content-type", "").startswith("application/json"):
            data = json.loads(b"".join([part async for part in response.body_iterator]))
            headers = dict(response.headers)
            headers.pop("content-length", None)
            headers["cache-control"] = "no-store"
            return JSONResponse(_masked(data), status_code=response.status_code, headers=headers)
        if "/deep-dive/exports/" in path and path.endswith("/summary"):
            return response
        return Response(status_code=403)


@pytest.mark.skipif(
    bool(os.getenv("FRAUD_BUSTER_TEST_DATABASE_URL")), reason="Use disposable PostgreSQL only"
)
def test_recording_server(api_env, tmp_path, monkeypatch):
    env = api_env
    app = env["app"]
    settings = app.state.settings
    settings.update(authority_settings(settings, tmp_path / "demo-authority.json"))
    settings.update(provider_source_roots=[tmp_path], deep_dive_file=tmp_path / "empty-registry.json")
    env["actor"] = dict(sub="fictional-analyst", roles=["analyst"], data_scopes=[SCOPE])
    monkeypatch.delenv("FRAUD_BUSTER_DEEP_DIVE_FILE", raising=False)
    monkeypatch.delenv("FRAUD_BUSTER_DRAFT_TRIAL_FILE", raising=False)
    filename = os.getenv("FRAUD_BUSTER_DEMO_BUNDLE")
    if filename:
        try:
            case = _historical(env, filename)
        except Exception:
            pytest.fail(
                "Historical registration failed. Check protected inputs and replay.", pytrace=False
            )
        _recording_filter(app)
    else:
        from deep_fixtures.demo import seed_demo

        scenario = os.getenv("DEEP_SCENARIO")
        case = seed_demo(env, tmp_path, **({"scenario": scenario} if scenario else {}))

    if os.getenv("FRAUD_BUSTER_EXCEPTION_DEMO") == "1":
        from fraud_buster.automation.replay import prepare_episode
        report = None
        if filename:
            from fraud_buster.deep_dive.replay_receipt import _receipt
            pinned = case["provider_refs"][0]["bundle"]
            report = _receipt(pinned, exhibit(pinned))
        prepare_episode(env["db"],case,env["actor"],report,settings)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=int(os.getenv("FRAUD_BUSTER_DEMO_PORT", "8082")),
        access_log=False,
        proxy_headers=False,
        log_level="critical",
    )
    server = uvicorn.Server(config)

    @app.get("/__test__/deep")
    def bootstrap(request: Request):
        if request.client.host != "127.0.0.1" or "origin" in request.headers:
            return Response(status_code=403)
        tokens = {
            sub: env["token"](sub=sub, roles=["reviewer"], data_scopes=[SCOPE])
            for sub in ("r1", "r2", "r3")
        }
        return JSONResponse(
            dict(
                analyst=env["token"](data_scopes=[SCOPE]),
                **tokens,
                case_id=case["case_id"],
                classification="historical" if filename else "synthetic",
            ),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/__test__/shutdown")
    def shutdown(request: Request):
        if request.client.host != "127.0.0.1" or "origin" in request.headers:
            return Response(status_code=403)
        server.should_exit = True
        return {"stopped": True}

    server.run()
