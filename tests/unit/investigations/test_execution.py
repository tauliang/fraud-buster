import subprocess
from pathlib import Path
from importlib.metadata import version
import pytest
from fraud_scout.investigations.execution import verify_execution
from fraud_scout.investigations.io import digest


def repository(tmp_path):
    root=tmp_path/'repo';root.mkdir();(root/'src/fraud_scout').mkdir(parents=True);(root/'requirements').mkdir();(root/'config/adapters').mkdir(parents=True)
    (root/'src/fraud_scout/example.py').write_text('VALUE=1\n');(root/'requirements/models.lock').write_text('optional model lock fixture\n')
    (root/'uv.lock').write_text('\n'.join(f'[[package]]\nname="{p}"\nversion="{version(p)}"' for p in ('duckdb','pyarrow','pydantic','psutil')))
    def git(*args):return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.DEVNULL,text=True).strip()
    git('init');git('add','.');git('-c','user.name=Synthetic Test','-c','user.email=test@example.invalid','commit','-m','fixture')
    return root,dict(transform_commit=git('rev-parse','HEAD'),dependency_lock_hash=digest(root/'uv.lock'))


def test_changed_implementation_or_lock_cannot_reuse_completed_execution(tmp_path):
    root,cfg=repository(tmp_path);verify_execution(cfg,root)
    with pytest.raises(ValueError,match='lock identity'):verify_execution(cfg|dict(dependency_lock_hash='a'*64),root)
    (root/'src/fraud_scout/example.py').write_text('VALUE=2\n')
    with pytest.raises(ValueError,match='implementation differs'):verify_execution(cfg,root)
    (root/'src/fraud_scout/example.py').write_text('VALUE=1\n');(root/'src/fraud_scout/untracked.py').write_text('VALUE=3\n')
    with pytest.raises(ValueError,match='file set differs'):verify_execution(cfg,root)
    with pytest.raises(ValueError):verify_execution(cfg|dict(transform_commit='0'*40),root)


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
    from fraud_scout.investigations.execution import ExecutionLimit, run_supervised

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
    from fraud_scout.investigations.execution import ExecutionLimit, run_supervised
    from fraud_scout.investigations.io import process_rss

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
    from fraud_scout.investigations.execution import run_supervised

    metrics = {}
    assert run_supervised(completed_worker, (3, tmp_path / 'spill'), deadline=time.monotonic() + 5,
                          work=tmp_path, metrics=metrics) == {'value': 3}
    assert 0 < metrics['elapsed_seconds'] < 5
    assert metrics['peak_rss_bytes'] > 0
    assert metrics['sampled_peak_spill_bytes'] == 2048


def test_supervisor_rejects_worker_failure_and_cleans_result(tmp_path):
    import time
    from fraud_scout.investigations.execution import run_supervised

    metrics = {}
    with pytest.raises(ValueError, match='execution_worker_failed'):
        run_supervised(failed_worker, (), deadline=time.monotonic() + 5, work=tmp_path, metrics=metrics)
    assert not list(tmp_path.iterdir())
    assert metrics['elapsed_seconds'] > 0
