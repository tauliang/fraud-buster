"""Run one operator-approved edition on a single private POSIX volume."""

import csv
import fcntl
import hashlib
import json
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from threading import Event, Thread

import duckdb
import pyarrow
import pyarrow.parquet as pq


# The replay CLI, HTTP handlers and case workflow do not transform evidence.
# Pin the implementation of each release stage, including packet assembly.
ANALYTICS = (
    "release",
    "screen",
    "administrative",
    "dental",
    "homecare",
    "continuity",
    "network",
    "requests",
    "packet",
)


def baseline():
    return json.loads(Path(__file__).with_name("baseline.json").read_text())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))


def identity(data):
    return hashlib.sha256(canonical(data).encode()).hexdigest()


class Blocked(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def verify(path, entry):
    require(path.is_file(), "missing")
    require(path.stat().st_size == entry["bytes"], "size")
    require(digest(path) == entry["sha256"], "digest")
    if path.suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream)
            require(next(rows) == entry["schema"], "schema")
            count = sum(1 for _ in rows)
    else:
        require(
            {f.name: str(f.type) for f in pq.read_schema(path)} == entry["schema"],
            "schema",
        )
        count = pq.read_metadata(path).num_rows
    require(count == entry["rows"], "rows")


def mount(db, ctx):
    cat = ctx["catalog"]
    db.execute(
        "create table editions(source varchar, known_at date, as_of date, preliminary_from date, sha256 varchar)"
    )
    for key, entry in cat["sources"].items():
        path = str(ctx["paths"][key]).replace("'", "''")
        if key == "oig":
            db.execute(f"""create view oig as select row_number() over ()-1 ref_ord,*
                 from read_csv('{path}',header=true,all_varchar=true,parallel=false,null_padding=true)""")
        else:
            db.execute(
                f"create view {key} as from read_parquet('{path}',file_row_number=true)"
            )
        db.execute(
            "insert into editions values (?,?,?,?,?)",
            [
                key,
                entry["known_at"],
                cat["as_of"],
                cat["preliminary_from"],
                entry["sha256"],
            ],
        )


@contextmanager
def database(ctx):
    with tempfile.TemporaryDirectory(dir=ctx["root"]) as spill:
        with duckdb.connect(config={**ctx["budget"], "temp_directory": spill}) as db:
            done = Event()

            def watch():
                while not done.wait(0.25):
                    if ctx["stop"]():
                        db.interrupt()

            watcher = Thread(target=watch, daemon=True)
            watcher.start()
            try:
                mount(db, ctx)
                yield db
            finally:
                done.set()
                watcher.join()


def files(folder):
    return {
        str(p.relative_to(folder)): digest(p)
        for p in sorted(folder.rglob("*"))
        if p.is_file() and p != folder / "stage.json"
    }


def execute(ctx, name, operation):
    root = ctx["root"]
    target = root / name
    if target.exists():
        record = json.loads((target / "stage.json").read_text())
        hashes = files(target)
        require(
            hashes == record["files"] and hashes.get("result.json") == record["result"],
            "checkpoint_integrity",
        )
        return record
    work = Path(tempfile.mkdtemp(dir=root))
    start = time.monotonic()
    try:
        with database(ctx) as db:
            result = operation(ctx, db, work)
        require(not ctx["stop"](), ctx["stop"]())
        (work / "result.json").write_text(canonical(result))
        hashes = files(work)
        record = dict(
            files=hashes,
            result=hashes["result.json"],
            seconds=round(time.monotonic() - start, 3),
        )
        (work / "stage.json").write_text(canonical(record))
        work.rename(target)
        return record
    finally:
        if work.exists():
            shutil.rmtree(work)


def run(settings, stages):
    """Trusted operator settings only. A stage writes to its own unpublished directory."""
    stage = "catalog"
    response = {}
    deadline = time.monotonic() + float(settings.get("seconds", 3600))

    def stop():
        if settings.get("cancelled", lambda: False)():
            return "cancelled"
        return "timeout" if time.monotonic() >= deadline else ""

    try:
        cat = settings.get("catalog") or baseline()
        require(set(cat["sources"]) == set(baseline()["sources"]), "catalog")
        start, prelim, end, cutoff = [
            date.fromisoformat(cat[k])
            for k in ("start", "preliminary_from", "end", "as_of")
        ]
        require(start <= prelim <= end <= cutoff, "catalog")
        threads = int(settings.get("threads", 4))
        memory = int(settings.get("memory_mb", 3500))
        require(1 <= threads <= 16 and 128 <= memory <= 16384, "budget")
        output = Path(settings["output_root"]).resolve()
        paths = {}
        for stage, entry in sorted(cat["sources"].items()):
            require(not stop(), stop())
            require(date.fromisoformat(entry["known_at"]) <= cutoff, "unavailable")
            root = Path(
                settings["reference_root" if stage == "oig" else "raw_root"]
            ).resolve()
            require(
                not output.is_relative_to(root) and not root.is_relative_to(output),
                "unsafe_output",
            )
            path = root / entry["name"]
            require(
                entry["name"] == path.name
                and not path.is_symlink()
                and not set("[]?*") & set(path.name),
                "unsafe_source",
            )
            verify(path, entry)
            paths[stage] = path
        stage = "checkpoint"
        policy = dict(
            catalog=cat,
            policy="oig-v1",
            code={
                f"{name}.py": digest(Path(__file__).with_name(f"{name}.py"))
                for name in ANALYTICS
            },
            stages=list(stages),
            python=sys.version.split()[0],
            duckdb=duckdb.__version__,
            arrow=pyarrow.__version__,
        )
        run_id = identity(policy)
        response.update(run_id=run_id)
        root = output / run_id
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        ctx = dict(
            run_id=run_id,
            root=root,
            paths=paths,
            catalog=cat,
            stop=stop,
            budget=dict(
                threads=threads,
                memory_limit=f"{memory}MB",
                preserve_insertion_order=False,
            ),
        )
        with (root / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            records = {}
            for stage, operation in stages.items():
                require(not stop(), stop())
                records[stage] = execute(ctx, stage, operation)
            require(not stop(), stop())
            manifest = policy | dict(records=records, run_id=run_id)
            pending = root / "pending.json"
            pending.write_text(canonical(manifest))
            pending.replace(root / "complete.json")
        return dict(status="complete", **response)
    except Blocked as exc:
        return dict(status="blocked", stage=stage, reason=str(exc), **response)
    except Exception:
        # Never surface DuckDB errors containing file paths or source values.
        return dict(
            status="retry", stage=stage, reason=stop() or "stage_failure", **response
        )


def watch(connection, actor, settings):
    if "administrator" not in actor.get("roles", []):
        return dict(status="blocked", stage="authorization", reason="denied")
    if settings.get("verify_only"):
        return run(settings, {})
    from .packet import prepare

    return prepare(connection, actor, settings)
