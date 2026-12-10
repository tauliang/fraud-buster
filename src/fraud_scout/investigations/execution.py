"""Verify runtime provenance and supervise bounded investigation workers."""
import json
import multiprocessing
import os
import signal
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from importlib.metadata import version
from uuid import uuid4

import psutil

from fraud_scout.contracts.identity import canonical_json
from fraud_scout.investigations.io import digest
from fraud_scout.models.experiments import _model_lock


def verify_execution(config,repository=None):
    root=Path(repository or Path(__file__).resolve().parents[3])
    commit=config['transform_commit']
    try:
        tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',commit,'src/fraud_scout','requirements/models.lock','uv.lock','config/adapters'],cwd=root,stderr=subprocess.DEVNULL,text=True).splitlines()
        current={str(p.relative_to(root)) for p in (root/'src/fraud_scout').rglob('*.py')}|{'requirements/models.lock','uv.lock'}
        current|={str(p.relative_to(root)) for p in (root/'config/adapters').glob('*.json')}
        expected={p for p in tracked if p.endswith(('.py','.json')) or p in ('uv.lock','requirements/models.lock')}
        if current!=expected:raise ValueError('Declared implementation file set differs')
        for name in sorted(expected):
            original=subprocess.check_output(['git','show',commit+':'+name],cwd=root,stderr=subprocess.DEVNULL)
            if original!=(root/name).read_bytes():raise ValueError('Running implementation differs from declared commit')
        if digest(root/'uv.lock')!=config['dependency_lock_hash']:raise ValueError('Dependency lock identity differs')
        locked={p['name']:p['version'] for p in tomllib.loads((root/'uv.lock').read_text())['package'] if 'version' in p}
        for package in ('duckdb','pyarrow','pydantic','psutil'):
            if version(package)!=locked[package]:raise ValueError('Runtime differs from dependency lock')
        _model_lock()
    except (subprocess.CalledProcessError,OSError,KeyError) as exc:raise ValueError('Declared implementation cannot be verified') from exc


class ExecutionLimit(ValueError):
    """A named budget stop that cannot be published as a complete stage."""


def _worker_entry(function, args, output):
    # Give the worker and any descendants a private process group.
    os.setsid()
    output.write_bytes(canonical_json(function(*args)))


if sys.platform == 'darwin':
    import ctypes

    _list_children = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True).proc_listchildpids
    _list_children.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    _list_children.restype = ctypes.c_int


def _worker_descendants(worker):
    if sys.platform != 'darwin':
        return worker.children(recursive=True)
    # macOS can permit inspecting a worker's processes while denying access
    # to the system-wide process table that psutil.children() enumerates.
    pending = [worker.pid]
    descendants = []
    while pending:
        pid = pending.pop()
        capacity = 32
        while True:
            buffer = (ctypes.c_int * capacity)()
            count = _list_children(pid, buffer, ctypes.sizeof(buffer))
            if count < capacity:
                break
            capacity *= 2
        for child_pid in buffer[:count]:
            if not child_pid:
                continue
            try:
                descendants.append(psutil.Process(child_pid))
            except psutil.NoSuchProcess:
                continue
            pending.append(child_pid)
    return descendants


def _aggregate_rss(process, worker):
    try:
        members = [worker, *_worker_descendants(worker)]
    except psutil.NoSuchProcess:
        members = []
    rss = process.memory_info().rss
    for member in members:
        try:
            rss += member.memory_info().rss
        except psutil.NoSuchProcess:
            pass
    return rss


def _check_budget(deadline, rss_limit_bytes, metrics):
    if metrics['peak_rss_bytes'] > rss_limit_bytes:
        raise ExecutionLimit('execution_rss_exceeded')
    if time.monotonic() >= deadline:
        raise ExecutionLimit('execution_deadline_exceeded')


def _spill_bytes(work):
    size = 0
    for path in (work / 'spill').glob('*.tmp'):
        try:
            size += path.stat().st_size
        except FileNotFoundError:
            pass
    return size


def run_supervised(function, args, *, deadline, work, metrics, rss_limit_bytes=8 * 1024**3):
    """Run a worker under an absolute deadline and aggregate sampled RSS limit."""
    parent = psutil.Process()
    started = time.monotonic()
    metrics.update(peak_rss_bytes=parent.memory_info().rss, sampled_peak_spill_bytes=0)
    output = work / f'.worker-result-{uuid4().hex}.json'
    context = multiprocessing.get_context('spawn')
    worker = context.Process(target=_worker_entry, args=(function, args, output))
    try:
        _check_budget(deadline, rss_limit_bytes, metrics)
        worker.start()
        try:
            child = psutil.Process(worker.pid)
        except psutil.NoSuchProcess:
            child = None
        while worker.is_alive():
            if child is not None:
                metrics['peak_rss_bytes'] = max(metrics['peak_rss_bytes'], _aggregate_rss(parent, child))
            metrics['sampled_peak_spill_bytes'] = max(metrics['sampled_peak_spill_bytes'], _spill_bytes(work))
            _check_budget(deadline, rss_limit_bytes, metrics)
            worker.join(timeout=min(max(0, deadline - time.monotonic()), 0.05))
        _check_budget(deadline, rss_limit_bytes, metrics)
        if worker.exitcode != 0 or not output.exists():
            raise ValueError('execution_worker_failed')
        result = json.loads(output.read_bytes())
        metrics['peak_rss_bytes'] = max(metrics['peak_rss_bytes'], parent.memory_info().rss)
        _check_budget(deadline, rss_limit_bytes, metrics)
        return result
    finally:
        if worker.pid is not None and worker.is_alive():
            try:
                os.killpg(worker.pid, signal.SIGKILL)
            except ProcessLookupError:
                # The deadline can arrive before the child calls setsid().
                worker.kill()
            worker.join()
        worker.close()
        output.unlink(missing_ok=True)
        metrics['elapsed_seconds'] = time.monotonic() - started
