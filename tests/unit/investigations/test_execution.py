import subprocess
from pathlib import Path
from importlib.metadata import version
import pytest
from fraud_buster.investigations.execution import verify_execution
from fraud_buster.investigations.io import digest


def repository(tmp_path):
    root=tmp_path/'repo';root.mkdir();(root/'src/fraud_buster').mkdir(parents=True);(root/'requirements').mkdir();(root/'config/adapters').mkdir(parents=True)
    (root/'src/fraud_buster/example.py').write_text('VALUE=1\n');(root/'requirements/models.lock').write_text('optional model lock fixture\n')
    (root/'src/fraud_buster/oig').mkdir()
    (root/'src/fraud_buster/oig/baseline.json').write_text('{"leads": 11}\n')
    (root/'uv.lock').write_text('\n'.join(f'[[package]]\nname="{p}"\nversion="{version(p)}"' for p in ('duckdb','pyarrow','pydantic','psutil')))
    def git(*args):return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.DEVNULL,text=True).strip()
    git('init');git('add','.');git('-c','user.name=Synthetic Test','-c','user.email=test@example.invalid','commit','-m','fixture')
    return root,dict(transform_commit=git('rev-parse','HEAD'),dependency_lock_hash=digest(root/'uv.lock'))


def test_changed_implementation_or_lock_cannot_reuse_completed_execution(tmp_path):
    root,cfg=repository(tmp_path);verify_execution(cfg,root)
    with pytest.raises(ValueError,match='lock identity'):verify_execution(cfg|dict(dependency_lock_hash='a'*64),root)
    (root/'src/fraud_buster/example.py').write_text('VALUE=2\n')
    with pytest.raises(ValueError,match='implementation differs'):verify_execution(cfg,root)
    (root/'src/fraud_buster/example.py').write_text('VALUE=1\n');(root/'src/fraud_buster/untracked.py').write_text('VALUE=3\n')
    with pytest.raises(ValueError,match='file set differs'):verify_execution(cfg,root)
    with pytest.raises(ValueError):verify_execution(cfg|dict(transform_commit='0'*40),root)


def test_provenance_checks_packaged_reference_data(tmp_path):
    root, cfg = repository(tmp_path)
    baseline = root / 'src/fraud_buster/oig/baseline.json'
    verify_execution(cfg, root)
    baseline.write_text('{"leads": 1}\n')
    with pytest.raises(ValueError, match='implementation differs'):
        verify_execution(cfg, root)
    baseline.unlink()
    with pytest.raises(ValueError, match='file set differs'):
        verify_execution(cfg, root)


def stalled_worker(marker):
    import time

    marker.write_text('started')
    time.sleep(30)


def resident_worker(marker):
    import sys

    # The direct worker fits under the limit. Its numerical subprocess does not.
    subprocess.run([sys.executable, '-c', '''
import sys, time
from pathlib import Path
Path(sys.argv[1]).write_text('started')
block = bytearray(160 * 1024**2)
for offset in range(0, len(block), 4096):
    block[offset] = 1
time.sleep(30)
''', str(marker)], check=True)


def completed_worker(value, spill):
    import time

    spill.mkdir()
    (spill / 'duckdb_temp_storage_DEFAULT-0.tmp').write_bytes(b'0' * 2048)
    time.sleep(0.2)
    return {'value': value}


def failed_worker():
    raise RuntimeError('synthetic worker failure')


def test_supervisor_terminates_a_stalled_numerical_worker(tmp_path):
    import time
    from fraud_buster.investigations.execution import ExecutionLimit, run_supervised

    marker = tmp_path / 'started'
    metrics = {}
    started = time.monotonic()
    with pytest.raises(ExecutionLimit, match='execution_deadline_exceeded'):
        run_supervised(stalled_worker, (marker,), deadline=started + 2, work=tmp_path, metrics=metrics)
    assert marker.read_text() == 'started'
    assert time.monotonic() - started < 5
    assert metrics['peak_rss_bytes'] > 0
    assert metrics['elapsed_seconds'] >= 2


def test_supervisor_includes_descendant_resident_memory(tmp_path):
    import time
    from fraud_buster.investigations.execution import ExecutionLimit, run_supervised
    from fraud_buster.investigations.io import process_rss

    marker = tmp_path / 'started'
    metrics = {}
    limit = process_rss() + 128 * 1024**2
    started = time.monotonic()
    with pytest.raises(ExecutionLimit, match='execution_rss_exceeded'):
        run_supervised(resident_worker, (marker,), deadline=started + 8, work=tmp_path,
                       metrics=metrics, rss_limit_bytes=limit)
    assert marker.read_text() == 'started'
    assert metrics['peak_rss_bytes'] > limit
    assert time.monotonic() - started < 6


def test_supervisor_returns_complete_result(tmp_path):
    import time
    from fraud_buster.investigations.execution import run_supervised

    metrics = {}
    assert run_supervised(completed_worker, (3, tmp_path / 'spill'), deadline=time.monotonic() + 5,
                          work=tmp_path, metrics=metrics) == {'value': 3}
    assert 0 < metrics['elapsed_seconds'] < 5
    assert metrics['peak_rss_bytes'] > 0
    assert metrics['sampled_peak_spill_bytes'] == 2048


def test_supervisor_can_run_in_a_thread_without_changing_sigterm_handler(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import signal
    import time

    from fraud_buster.investigations.execution import run_supervised

    original = signal.getsignal(signal.SIGTERM)
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(run_supervised, completed_worker, (3, tmp_path / 'spill'),
                             deadline=time.monotonic() + 5, work=tmp_path, metrics={}).result()
    assert result == {'value': 3}
    assert signal.getsignal(signal.SIGTERM) == original


def test_supervisor_rejects_worker_failure_and_cleans_result(tmp_path):
    import time
    from fraud_buster.investigations.execution import run_supervised

    metrics = {}
    with pytest.raises(ValueError, match='execution_worker_failed'):
        run_supervised(failed_worker, (), deadline=time.monotonic() + 5, work=tmp_path, metrics=metrics)
    assert not list(tmp_path.iterdir())
    assert metrics['elapsed_seconds'] > 0


def _start_sleeper(marker):
    import sys
    import time

    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    marker.write_text(str(child.pid))
    time.sleep(0.1)
    return child


def orphaning_worker(marker):
    _start_sleeper(marker)
    raise RuntimeError('leader exited first')


def wall_limited_worker(marker, late):
    import time

    _start_sleeper(marker)
    time.sleep(0.8)
    late.touch()
    return {'finished': True}


def test_forward_wall_clock_stops_active_worker_and_descendant_before_monotonic_limit(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace
    from fraud_buster.investigations import execution

    marker, late = tmp_path / 'descendant', tmp_path / 'finished'
    metrics = {}
    started = time.monotonic()
    monkeypatch.setattr(execution, 'time', SimpleNamespace(monotonic=time.monotonic,
        time_ns=lambda: time.time_ns() + (31 * 10**9 if marker.exists() else 0)))

    with pytest.raises(execution.ExecutionLimit, match='execution_deadline_exceeded'):
        execution.run_supervised(wall_limited_worker, (marker, late), deadline=started + 30,
                                 work=tmp_path, metrics=metrics)

    assert marker.exists() and not late.exists()
    _assert_descendant_stopped(marker)
    assert 0 < metrics['elapsed_seconds'] < 30
    assert metrics['peak_rss_bytes'] > 0
    assert not list(tmp_path.glob('.worker-result-*.json'))


def _assert_descendant_stopped(marker):
    import time
    import psutil

    pid = int(marker.read_text())
    until = time.monotonic() + 2
    while time.monotonic() < until:
        try:
            if psutil.Process(pid).status() in {psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD}:
                return
        except psutil.NoSuchProcess:
            return
        time.sleep(0.02)
    # Clean up only the subprocess created for this test before reporting RED.
    psutil.Process(pid).kill()
    pytest.fail('The supervised descendant survived cleanup')


def test_supervisor_cleans_owned_group_after_worker_leader_exits(tmp_path):
    import time
    from fraud_buster.investigations.execution import run_supervised

    marker = tmp_path / 'descendant'
    with pytest.raises(ValueError, match='execution_worker_failed'):
        run_supervised(orphaning_worker, (marker,), deadline=time.monotonic() + 5,
                       work=tmp_path, metrics={})
    _assert_descendant_stopped(marker)


@pytest.mark.parametrize('abrupt', [False, True])
def test_parent_termination_stops_supervised_group(tmp_path, abrupt):
    import signal
    import sys
    import time

    script = tmp_path / 'stop_fixture.py'
    marker = tmp_path / 'descendant'
    script.write_text('''
import signal, subprocess, sys, time
from pathlib import Path
from fraud_buster.investigations.execution import ExecutionLimit, run_supervised

def numerical_worker(marker):
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    marker.write_text(str(child.pid))
    child.wait()

if __name__ == '__main__':
    marker = Path(sys.argv[1])
    original_handler = signal.getsignal(signal.SIGTERM)
    try:
        run_supervised(numerical_worker, (marker,), deadline=time.monotonic() + 20,
                       work=marker.parent, metrics={})
    except ExecutionLimit as exc:
        print(str(exc), signal.getsignal(signal.SIGTERM) == original_handler)
''')
    process = subprocess.Popen([sys.executable, str(script), str(marker)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 5
        while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert marker.exists(), 'Fixture did not start its numerical descendant'
        process.send_signal(signal.SIGKILL if abrupt else signal.SIGTERM)
        output, error = process.communicate(timeout=5)
        if abrupt:
            assert process.returncode == -signal.SIGKILL
        else:
            assert process.returncode == 0, error
            assert output.strip() == 'execution_cancelled True'
        _assert_descendant_stopped(marker)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        if marker.exists():
            import psutil
            try:
                child = psutil.Process(int(marker.read_text()))
                if child.status() != psutil.STATUS_ZOMBIE:
                    child.kill()
            except psutil.NoSuchProcess:
                pass


def test_expired_budget_starts_no_numerical_worker(tmp_path):
    import time
    from fraud_buster.investigations.execution import ExecutionLimit,run_supervised
    marker=tmp_path/'unexpected'
    with pytest.raises(ExecutionLimit,match='execution_deadline_exceeded'):
        run_supervised(stalled_worker,(marker,),deadline=time.monotonic()-1,work=tmp_path,metrics={})
    assert not marker.exists() and not list(tmp_path.glob('.worker-result-*'))


def bootstrap_disconnect(control):
    import time
    control.close()
    time.sleep(30)


def test_bootstrap_disconnect_terminates_unconfirmed_worker(tmp_path,monkeypatch):
    import time,multiprocessing
    import fraud_buster.investigations.execution as execution
    real=multiprocessing.get_context('spawn')
    class BootstrapContext:
        Pipe=staticmethod(real.Pipe)
        @staticmethod
        def Process(*,target,args):return real.Process(target=bootstrap_disconnect,args=(args[-1],))
    monkeypatch.setattr(execution.multiprocessing,'get_context',lambda *a:BootstrapContext())
    start=time.monotonic()
    with pytest.raises(ValueError,match='execution_worker_failed'):
        execution.run_supervised(completed_worker,(1,tmp_path/'spill'),deadline=start+5,work=tmp_path,metrics={})
    assert time.monotonic()-start<5 and not list(tmp_path.iterdir())


def test_live_process_is_not_mistaken_for_dead_during_mac_cleanup():
    import sys,os
    import fraud_buster.investigations.execution as execution
    if sys.platform!='darwin':pytest.skip('Native libproc observation requires macOS')
    assert execution._darwin_worker_is_live(os.getpid(),False) is True
