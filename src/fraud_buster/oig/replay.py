"""Opt-in historical operator replay. No connection string or live database is accepted."""

import argparse
import json
import os
import resource
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier

import psycopg
import uvicorn
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from fraud_buster.api.app import create_app
from fraud_buster.api.catalog import CatalogReads

from . import packet, release, screen, verification

PROJECT = Path(__file__).resolve().parents[3]
COHORT = "oig-historical"
BIND = "127.0.0.1"
PORT = 8096
PASSES = ("first", "second", "recovery")


def actor():
    return dict(
        sub="investigator",
        roles=["analyst", "administrator"],
        data_scopes=packet.grants(COHORT),
    )


@contextmanager
def postgres():
    """Local, Unix socket only. A fresh private cluster owns all writes."""
    release.require(
        not any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")),
        "postgres_environment",
    )
    with tempfile.TemporaryDirectory(prefix="oig-", dir="/tmp") as folder:
        root = Path(folder)
        data = str(root / "pg")

        server = shutil.which("postgres")
        release.require(server, "postgres_server_unavailable")
        binaries = Path(server).resolve().parent

        def pg(executable, *args):
            subprocess.run(
                [binaries / executable, *args],
                check=True,
                capture_output=True,
                env={k: v for k, v in os.environ.items() if not k.startswith("PG")},
            )

        pg(
            "initdb",
            "-D",
            data,
            "-A",
            "trust",
            "-U",
            "postgres",
            "--locale=C",
            "--encoding=UTF8",
        )
        pg(
            "pg_ctl",
            "-D",
            data,
            "-l",
            str(root / "postgres.log"),
            "-o",
            f"-h '' -k {root}",
            "-w",
            "start",
        )
        try:
            with psycopg.connect(
                host=str(root),
                hostaddr="",
                port=5432,
                user="postgres",
                dbname="postgres",
                autocommit=True,
            ) as db:
                with db.transaction():
                    for path in sorted((PROJECT / "migrations").glob("*.sql")):
                        db.execute(path.read_text())
                yield db
        finally:
            pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


def completed(folder):
    """Verify every staged artifact and the pinned inputs before fast local restore."""
    paths = list(folder.glob("*/complete.json"))
    release.require(len(paths) == 1, "expected_one_complete_run")
    root = paths[0].parent
    release.require(
        not root.is_symlink()
        and not root.stat().st_mode & 0o077
        and not any(p.is_symlink() for p in root.rglob("*")),
        "private_run_required",
    )
    manifest = json.loads(paths[0].read_text())
    policy = {k: v for k, v in manifest.items() if k not in ("run_id", "records")}
    release.require(
        manifest["run_id"] == root.name == release.identity(policy), "run_identity"
    )
    release.require(policy["catalog"] == release.baseline(), "edition")
    release.require(policy["stages"] == list(packet.stages()), "stages")
    release.require(
        policy["code"]
        == {
            f"{name}.py": release.digest(Path(release.__file__).with_name(f"{name}.py"))
            for name in release.ANALYTICS
        },
        "analytical_code_changed",
    )
    for stage in policy["stages"]:
        record = manifest["records"][stage]
        files = release.files(root / stage)
        release.require(
            files == record["files"] and files.get("result.json") == record["result"],
            "checkpoint_integrity",
        )
    results = packet.load(root, "packets")
    release.require(
        results
        and all(
            v["packet"]["tag"] == tag and v["episode"]["tag"] == tag
            for tag, v in results.items()
        ),
        "packet_membership",
    )
    return root, manifest, results


def deliver(db, person, run_id, results):
    items = packet.publish(db, person, {"cohort": COHORT}, run_id, results)
    outcomes = dict(Counter(r["action"] for r in items))
    return dict(
        status="complete" if "exception" not in outcomes else "partial",
        outcomes=outcomes,
    )


def local_app(db, run_id, results):
    def redeliver(connection, actor):
        return deliver(connection, actor, run_id, results)

    app = create_app(
        dict(
            auth_mode="local", bind=BIND, oig_local_demo=True, oig_redeliver=redeliver
        ),
        dict(
            catalog=CatalogReads(db),
            connection=db,
            cursor_secret=secrets.token_bytes(32),
            development_principal=actor(),
        ),
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[BIND, "localhost"])

    @app.middleware("http")
    async def local_only(request, call_next):
        origin = request.headers.get("origin")
        if origin and origin not in {
            f"http://{BIND}:{PORT}",
            f"http://localhost:{PORT}",
        }:
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    app.mount("/", StaticFiles(directory=PROJECT / "web/dist", html=True))
    return app


def serve(output):
    root, _, results = completed(output / PASSES[0])
    with postgres() as db:
        for action in ("created", "reused"):
            receipt = deliver(db, actor(), root.name, results)
            release.require(
                receipt["outcomes"] == {action: len(results)}, "unexpected_publication"
            )
        uvicorn.run(
            local_app(db, root.name, results),
            host=BIND,
            port=PORT,
            proxy_headers=False,
            access_log=False,
        )


def _stop(*_):
    raise InterruptedError()


def _prepare_pass(settings, name):
    target = settings["output_root"] / name
    release.require(not target.exists(), "use_empty_output")
    settings = settings | {"output_root": target}
    stages = packet.stages()
    start = time.monotonic()
    if name == "recovery":
        stopped = release.run(settings, stages | {"administrative": _stop})
        release.require(
            stopped["status"] == "retry" and stopped["stage"] == "administrative",
            "interruption_expected",
        )
        root = target / stopped["run_id"]
        checkpoint = root / "screen/stage.json"
        before = checkpoint.stat().st_ino
        release.require(not (root / "complete.json").exists(), "partial_publication")
    result = release.run(settings, stages)
    release.require(result["status"] == "complete", "incomplete_replay")
    if name == "recovery":
        release.require(
            result["run_id"] == stopped["run_id"]
            and checkpoint.stat().st_ino == before,
            "checkpoint_not_reused",
        )
    return round(time.monotonic() - start, 3)


def _verify_sources(settings, root, manifest, results, growth):
    catalog = manifest["catalog"]
    paths = {}
    for key, entry in catalog["sources"].items():
        base = settings["reference_root" if key == "oig" else "raw_root"]
        source = base / entry["name"]
        release.require(not source.is_symlink(), "unsafe_source")
        release.verify(source, entry)
        paths[key] = source
    ctx = dict(
        root=root,
        catalog=catalog,
        paths=paths,
        stop=lambda: False,
        budget=dict(threads=4, memory_limit="3500MB", preserve_insertion_order=False),
    )
    checks = Counter(
        check["status"]
        for item in results.values()
        for check in item["packet"]["checks"].values()
    )
    release.require(set(checks) <= {"completed", "not_applicable"}, "blocked_checks")
    evidence = {
        tag: item["packet"]["evidence"] | {"views": item["packet"]["views"]}
        for tag, item in results.items()
    }
    with release.database(ctx) as db:
        screen.history(ctx, db)
        comparison = verification.verify(db, evidence, historical=True)
        if growth is not None:
            growth.update(verification.verify_growth(db, historical=True))
    return dict(checks=dict(checks), audit=comparison)


def _concurrent(db, run_id, results):
    # Workers use separate PostgreSQL connections to the same temporary socket.
    # The same input delivered twice must produce one case and one unsent draft.
    start = Barrier(2)

    def send(_):
        with psycopg.connect(db.info.dsn, autocommit=True) as other:
            start.wait(timeout=15)
            return deliver(other, actor(), run_id, results)["outcomes"]

    with ThreadPoolExecutor(2) as workers:
        outcomes = sum(
            (Counter(values) for values in workers.map(send, range(2))), Counter()
        )
    release.require(
        outcomes == {"created": len(results), "reused": len(results)}, "duplicate_work"
    )
    counts = db.execute("""
        select (select count(*) from review_case), (select count(*) from oig_packet),
               (select count(*) from oig_draft), (select count(*) from oig_pin),
               (select count(*) from oig_draft where body->>'sent' is distinct from 'false')
    """).fetchone()
    release.require(counts == (len(results),) * 4 + (0,), "publication_mismatch")
    return {
        "deliveries": dict(outcomes),
        "open_reviews": counts[0],
        "unsent_drafts": counts[2],
        "external_requests": counts[4],
    }


def inspect_run(settings, name, growth=None):
    root, manifest, results = completed(settings["output_root"] / name)
    audit = _verify_sources(settings, root, manifest, results, growth)
    with postgres() as db:
        publication = _concurrent(db, root.name, results)
        denied = packet.prepare(db, actor() | {"data_scopes": []}, {"cohort": COHORT})
        release.require(denied.get("reason") == "denied", "scope_not_revoked")
    stable = dict(
        run_id=root.name,
        evidence_sha256=release.identity(results),
        policy=manifest["policy"],
        stage_count=len(manifest["records"]),
        scope_revoked=True,
        **audit,
        **publication,
    )
    timing = {k: v["seconds"] for k, v in manifest["records"].items()}
    return stable, timing


def replay(args):
    root = args.output_root.resolve()
    settings = dict(
        raw_root=args.raw_root.resolve(),
        reference_root=args.reference_root.resolve(),
        output_root=root,
    )
    for source in (settings["raw_root"], settings["reference_root"]):
        release.require(
            not source.is_relative_to(root) and not root.is_relative_to(source),
            "unsafe_output",
        )
    release.require(not root.exists() or not any(root.iterdir()), "use_empty_output")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    release.require(not root.stat().st_mode & 0o077, "private_output_required")
    start = time.monotonic()
    stable = None
    timings = {}
    growth = {}
    for name in PASSES:
        elapsed = _prepare_pass(settings, name)
        result, stages = inspect_run(
            settings, name, growth if name == "first" else None
        )
        release.require(stable is None or result == stable, "nondeterministic_replay")
        stable = result
        timings[name] = dict(analysis_seconds=elapsed, stages=stages)
        print(f"{name} verified", flush=True)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    receipt = dict(
        stable=stable,
        growth=growth,
        clean_runs=2,
        interrupted_resumed=1,
        timings=timings,
        elapsed_seconds=round(time.monotonic() - start, 3),
        peak_rss_bytes=peak if sys.platform == "darwin" else peak * 1024,
    )
    (root / "receipt.json").write_text(release.canonical(receipt))
    print(release.canonical(receipt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--raw-root", type=Path)
    parser.add_argument("--reference-root", type=Path)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--serve-only", action="store_true")
    args = parser.parse_args()
    if not args.serve_only and not (args.raw_root and args.reference_root):
        parser.error("Replay needs both --raw-root and --reference-root")
    prior = os.umask(0o077)
    try:
        if not args.serve_only:
            replay(args)
        if args.serve or args.serve_only:
            serve(args.output_root)
    except release.Blocked as exc:
        raise SystemExit(f"Replay blocked ({exc})") from None
    except Exception:
        # Database errors may contain paths or source payloads.
        raise SystemExit(
            "Replay failed. Verify dependencies and approved inputs."
        ) from None
    finally:
        os.umask(prior)


if __name__ == "__main__":
    main()
