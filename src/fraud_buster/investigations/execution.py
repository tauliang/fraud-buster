"""Verify runtime provenance and supervise bounded investigation workers."""
import json
import multiprocessing
from multiprocessing.connection import wait
import os
import signal
import subprocess
import sys
from threading import Thread, current_thread, main_thread
import time
import tomllib
from pathlib import Path
from importlib.metadata import version
from uuid import uuid4

import psutil

from fraud_buster.contracts.identity import canonical_json
from fraud_buster.investigations.io import digest
from fraud_buster.models.experiments import _model_lock


_NANOSECONDS = 10**9


def verify_execution(config,repository=None):
    root=Path(repository or Path(__file__).resolve().parents[3])
    commit=config['transform_commit']
    try:
        tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',commit,'src/fraud_buster','requirements/models.lock','uv.lock','config/adapters'],cwd=root,stderr=subprocess.DEVNULL,text=True).splitlines()
        locks = {'requirements/models.lock', 'uv.lock'}
        # Include packaged reference data such as the OIG baseline on both sides.
        current = locks | {
            path.relative_to(root).as_posix()
            for folder in ('src/fraud_buster', 'config/adapters')
            for path in (root / folder).rglob('*')
            if path.is_file() and path.suffix in {'.py', '.json'}
        }
        expected = {p for p in tracked if p.endswith(('.py', '.json')) or p in locks}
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


def _worker_entry(function, args, output, control):
    # Give the worker and any descendants a private process group.
    os.setsid()
    control.send_bytes(b'ready')
    try:
        control.recv_bytes()
    except EOFError:
        return

    def stop_if_parent_disappears():
        try:
            control.recv_bytes()
        except EOFError:
            os.killpg(os.getpgrp(), signal.SIGKILL)

    Thread(target=stop_if_parent_disappears, daemon=True).start()
    output.write_bytes(canonical_json(function(*args)))


if sys.platform == 'darwin':
    import ctypes

    _libproc = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
    _list_children = _libproc.proc_listchildpids
    _list_children.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_int]
    _list_children.restype = ctypes.c_int
    _list_group = _libproc.proc_listpids
    _list_group.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_int]
    _list_group.restype = ctypes.c_int
    _PROC_PGRP_ONLY = 2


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


def run_supervised(function, args, *, deadline, work, metrics, rss_limit_bytes=8 * 1024**3,
                   wall_deadline_ns=None, on_wall_expiry=None):
    """Enforce both clocks and sampled aggregate RSS for a supervised worker."""
    parent = psutil.Process()
    started = time.monotonic()
    if wall_deadline_ns is None:
        wall_deadline_ns = time.time_ns() + int((deadline - started) * _NANOSECONDS)
    metrics.update(peak_rss_bytes=parent.memory_info().rss, sampled_peak_spill_bytes=0)
    output = work / f'.worker-result-{uuid4().hex}.json'
    context = multiprocessing.get_context('spawn')
    control, child_control = context.Pipe()
    worker = context.Process(target=_worker_entry, args=(function, args, output, child_control))
    group_ready = cancelled = worker_cleaned = False
    expired_wall_ns = None

    def cancel(_signal, _frame):
        # Defer cleanup to the supervisor, even if the signal arrives during start().
        nonlocal cancelled
        cancelled = True

    def check_budget():
        nonlocal expired_wall_ns
        wall_now = time.time_ns()
        if wall_now >= wall_deadline_ns:
            expired_wall_ns = wall_now
        if cancelled:
            raise ExecutionLimit('execution_cancelled')
        _check_budget(deadline, rss_limit_bytes, metrics)
        if expired_wall_ns is not None:
            raise ExecutionLimit('execution_deadline_exceeded')
        return min(deadline - time.monotonic(), (wall_deadline_ns - wall_now) / _NANOSECONDS)

    handles_sigterm = current_thread() is main_thread()
    previous_handler = signal.signal(signal.SIGTERM, cancel) if handles_sigterm else None
    try:
        check_budget()
        worker.start()
        child_control.close()
        exit_handle = worker.sentinel
        watched = [exit_handle, control]
        try:
            child = psutil.Process(worker.pid)
        except psutil.NoSuchProcess:
            child = None
        while True:
            if child is not None:
                metrics['peak_rss_bytes'] = max(metrics['peak_rss_bytes'], _aggregate_rss(parent, child))
            metrics['sampled_peak_spill_bytes'] = max(metrics['sampled_peak_spill_bytes'], _spill_bytes(work))
            remaining = check_budget()
            ready = wait(watched, timeout=min(max(0, remaining), 0.05))
            if exit_handle in ready:
                break
            if control in ready:
                watched.remove(control)
                try:
                    control.recv_bytes()
                except EOFError:
                    break
                group_ready = True
                check_budget()
                control.send_bytes(b'run')
        _stop_worker(worker, group_ready)
        worker_cleaned = True
        check_budget()
        if worker.exitcode != 0 or not output.exists():
            raise ValueError('execution_worker_failed')
        result = json.loads(output.read_bytes())
        metrics['peak_rss_bytes'] = max(metrics['peak_rss_bytes'], parent.memory_info().rss)
        check_budget()
        return result
    finally:
        try:
            if worker.pid is not None and not worker_cleaned:
                _stop_worker(worker, group_ready)
            control.close()
            child_control.close()
            worker.close()
            output.unlink(missing_ok=True)
            metrics['elapsed_seconds'] = time.monotonic() - started
            # Persist a sampled wall expiry after stopping the process group.
            if expired_wall_ns is not None and on_wall_expiry is not None:
                on_wall_expiry(expired_wall_ns)
        finally:
            if handles_sigterm:
                signal.signal(signal.SIGTERM, previous_handler)


def _stop_worker(worker, group_ready):
    # The sentinel reports exit without reaping. Keep the leader's PID reserved
    # until group cleanup, including when the leader exited before a descendant.
    # Before authorization the child has not started user code or descendants.
    try:
        if group_ready:
            os.killpg(worker.pid, signal.SIGKILL)
        else:
            os.kill(worker.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:
        # The macOS sandbox returns EPERM when a group contains only zombies.
        # Confirm there is no live recipient before treating it as already gone.
        if sys.platform != 'darwin' or _darwin_worker_is_live(worker.pid, group_ready):
            raise
    worker.join()


def _darwin_worker_is_live(pid, group_ready):
    members = [pid]
    if group_ready:
        capacity = 32
        while True:
            buffer = (ctypes.c_int * capacity)()
            ctypes.set_errno(0)
            size = _list_group(_PROC_PGRP_ONLY, pid, buffer, ctypes.sizeof(buffer))
            if size <= 0 and ctypes.get_errno():
                raise OSError(ctypes.get_errno(), 'Failed to inspect scoring worker group')
            if size < ctypes.sizeof(buffer):
                members = buffer[:size // ctypes.sizeof(ctypes.c_int)]
                break
            capacity *= 2
    for member in members:
        if not member:
            continue
        try:
            if psutil.Process(member).status() not in {psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD}:
                return True
        except psutil.NoSuchProcess:
            pass
    return False
