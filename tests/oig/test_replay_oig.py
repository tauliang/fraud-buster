"""Use tiny synthetic inputs. No CI shell-out to a real PostgreSQL cluster."""

import json
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fraud_buster.oig import replay
from fraud_buster.oig.release import Blocked

pytest_plugins = ("test_release",)


def test_actor_is_scoped():
    who = replay.actor()
    assert who["sub"] == "investigator"
    assert who["data_scopes"] == replay.packet.grants(replay.COHORT)


def _synthetic(monkeypatch, settings):
    def make(ctx, db, work):
        return {
            "O27": {
                "packet": {
                    "tag": "O27",
                    "evidence": {},
                    "views": {},
                    "checks": {"fixture": {"status": "completed"}},
                },
                "episode": {"tag": "O27"},
            }
        }

    monkeypatch.setattr(replay.release, "baseline", lambda: settings["catalog"])
    monkeypatch.setattr(
        replay.packet,
        "stages",
        lambda: {"screen": make, "administrative": make, "packets": make},
    )
    monkeypatch.setattr(replay.screen, "history", lambda *_: None)
    monkeypatch.setattr(
        replay.verification, "verify", lambda *_args, **_kwargs: {"rows": 1}
    )
    monkeypatch.setattr(
        replay.verification, "verify_growth", lambda *_args, **_kwargs: {"alerts": 2}
    )
    db = MagicMock()
    db.execute.return_value.fetchone.return_value = (1, 1, 1, 1, 0)
    monkeypatch.setattr(replay, "postgres", lambda: nullcontext(db))
    monkeypatch.setattr(replay.psycopg, "connect", lambda *_a, **_kw: nullcontext(db))
    actions = iter(["created", "reused"] * 3)
    monkeypatch.setattr(
        replay.packet, "publish", lambda *_: [{"action": next(actions)}]
    )
    return SimpleNamespace(**settings)


def test_private_replay_produces_only_safe_receipt_and_reuses_checkpoint(
    monkeypatch, settings
):
    args = _synthetic(monkeypatch, settings)
    replay.replay(args)
    text = (args.output_root / "receipt.json").read_text()
    receipt = json.loads(text)
    assert str(args.raw_root) not in text and "O27" not in text
    assert receipt["growth"] == {"alerts": 2}
    assert receipt["stable"]["deliveries"] == {"created": 1, "reused": 1}
    assert receipt["stable"]["external_requests"] == 0
    assert receipt["stable"]["scope_revoked"] is True
    assert receipt["stable"]["checks"] == {"completed": 1}
    assert set(receipt["timings"]) == {"first", "second", "recovery"}
    assert receipt["interrupted_resumed"] == 1
    with pytest.raises(Blocked, match="empty_output"):
        replay.replay(args)
    args.output_root = args.raw_root / "out"
    with pytest.raises(Blocked, match="unsafe_output"):
        replay.replay(args)


def test_fast_restore_checks_files_before_publication(monkeypatch, settings):
    args = _synthetic(monkeypatch, settings)
    replay._prepare_pass(settings, "first")
    root, _, _ = replay.completed(args.output_root / "first")
    (root / "screen/result.json").write_text("unverified")
    with pytest.raises(Blocked, match="checkpoint_integrity"):
        replay.serve(args.output_root)
    with pytest.raises(Blocked, match="complete_run"):
        replay.completed(args.output_root / "missing")


def test_loopback_only_and_no_reanalysis(monkeypatch, settings):
    args = _synthetic(monkeypatch, settings)
    replay._prepare_pass(settings, "first")
    monkeypatch.setattr(
        replay.release, "run", lambda *_: pytest.fail("unexpected rerun")
    )
    app = MagicMock()
    configure = MagicMock(return_value=app)
    run = MagicMock()
    monkeypatch.setattr(replay, "create_app", configure)
    monkeypatch.setattr(replay.uvicorn, "run", run)
    monkeypatch.setattr(replay, "StaticFiles", MagicMock())
    monkeypatch.setattr(
        sys, "argv", ["replay", "--output-root", str(args.output_root), "--serve-only"]
    )
    prior = replay.os.umask(0o077)
    try:
        replay.main()
    finally:
        replay.os.umask(prior)
    cfg, services = configure.call_args.args
    assert cfg["oig_local_demo"] is True and cfg["auth_mode"] == "local"
    assert cfg["bind"] == run.call_args.kwargs["host"] == "127.0.0.1"
    assert run.call_args.kwargs["port"] == 8096
    assert (
        not run.call_args.kwargs["access_log"]
        and not run.call_args.kwargs["proxy_headers"]
    )
    assert services["development_principal"] == replay.actor()
    app.mount.assert_called_once()
    assert cfg["oig_redeliver"](None, replay.actor())["outcomes"] == {"created": 1}


def test_cluster_teardown_on_error_and_refusal_of_redirect(monkeypatch, tmp_path):
    monkeypatch.setenv("PGHOSTADDR", "127.0.0.1")
    with pytest.raises(Blocked, match="postgres_environment"), replay.postgres():
        pytest.fail()
    for name in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"):
        monkeypatch.delenv(name, raising=False)
    command = MagicMock()
    connect = MagicMock()
    monkeypatch.setattr(replay.shutil, "which", lambda _: str(tmp_path / "postgres"))
    monkeypatch.setattr(replay.subprocess, "run", command)
    monkeypatch.setattr(replay.psycopg, "connect", connect)
    with pytest.raises(RuntimeError), replay.postgres():
        raise RuntimeError("forced stop")
    assert connect.call_args.kwargs["host"].startswith("/tmp/oig-")
    assert "-h ''" in " ".join(map(str, command.call_args_list[1].args[0]))
    assert command.call_args_list[-1].args[0][-1] == "stop"


def test_guard_against_checkpoint_corruption_and_leaked_permissions(
    monkeypatch, settings
):
    args = _synthetic(monkeypatch, settings)
    args.output_root.mkdir()
    args.output_root.chmod(0o755)
    with pytest.raises(Blocked, match="private_output_required"):
        replay.replay(args)
    args.output_root.chmod(0o700)
    monkeypatch.setattr(
        replay, "inspect_run", lambda _, name, growth: ({"run": name}, {})
    )
    with pytest.raises(Blocked, match="nondeterministic_replay"):
        replay.replay(args)


def test_cli_reports_only_safe_failures(monkeypatch, tmp_path):
    argv = ["replay", "--output-root", str(tmp_path)]
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(SystemExit) as exc:
        replay.main()
    assert exc.value.code == 2
    argv.extend(["--serve-only"])
    with pytest.raises(SystemExit, match="expected_one_complete_run"):
        replay.main()

    def unexpected(_):
        raise RuntimeError("private contents")

    monkeypatch.setattr(replay, "replay", unexpected)
    argv.pop()
    argv.extend(["--raw-root", "raw", "--reference-root", "ref"])
    with pytest.raises(SystemExit, match="Replay failed") as exc:
        replay.main()
    assert "private contents" not in str(exc.value)
