import json
import time

import pytest

from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.investigations.execution import ExecutionLimit
from fraud_buster.investigations.execution_budget import ExecutionBudget


PROTOCOL = '1' * 64


@pytest.fixture
def clock(monkeypatch):
    values = {'wall': 1_800_000_000 * 10**9, 'monotonic': 100.0}
    monkeypatch.setattr(time, 'time_ns', lambda: values['wall'])
    monkeypatch.setattr(time, 'monotonic', lambda: values['monotonic'])
    return values


def allocate(tmp_path, **settings):
    return ExecutionBudget.open({'build_root': str(tmp_path), 'timeout_seconds': 60} | settings,
                                PROTOCOL, PROTOCOL, time.monotonic())


def test_resume_reuses_only_unspent_wall_time(tmp_path, clock):
    first = allocate(tmp_path)
    assert first.check() == 160.0
    clock.update(wall=clock['wall'] + 42 * 10**9, monotonic=120.0)
    resumed = allocate(tmp_path)
    assert resumed.check() == 138.0
    assert resumed.measurements()['allocation_wall_elapsed_seconds'] == 42.0
    assert resumed.measurements()['campaign_elapsed_seconds'] == 0.0
    clock.update(wall=clock['wall'] + 18 * 10**9, monotonic=138.0)
    with pytest.raises(ExecutionLimit, match='execution_deadline_exceeded'):
        resumed.check()


def test_attempt_wall_clock_regression_fails_closed_on_resume(tmp_path, clock):
    first = allocate(tmp_path)
    clock.update(wall=clock['wall'] + 5 * 10**9, monotonic=105.0)
    first.check()
    clock['wall'] -= 10**9
    with pytest.raises(ExecutionLimit, match='execution_clock_regression'):
        allocate(tmp_path)


@pytest.mark.parametrize('settings', [{'threads': 3}, {'timeout_seconds': 120}])
def test_changed_execution_policy_cannot_replace_frozen_allocation(tmp_path, clock, settings):
    assert allocate(tmp_path).check() == 160.0
    with pytest.raises(ExecutionLimit, match='execution_allocation_integrity_failure'):
        allocate(tmp_path, **settings)
    assert allocate(tmp_path).check() == 160.0


@pytest.mark.parametrize('damage', ['malformed', 'checksum', 'unexpected', 'wrong_protocol', 'longer_deadline'])
def test_allocation_is_closed_and_bound_to_its_protocol(tmp_path, clock, damage):
    allocate(tmp_path)
    record_path, = tmp_path.glob('*.json')
    record = json.loads(record_path.read_bytes())
    if damage == 'malformed':
        record_path.write_text('{')
    else:
        record.pop('record_id')
        if damage == 'unexpected':
            record['unexpected'] = True
        if damage == 'wrong_protocol':
            record['protocol_id'] = '2' * 64
        if damage == 'longer_deadline':
            record['deadline_wall_ns'] += 10**9
        record['record_id'] = (canonical_id('investigation_execution_allocation', record)
                               if damage != 'checksum' else '0' * 64)
        record_path.write_bytes(canonical_json(record))
    with pytest.raises(ExecutionLimit, match='execution_allocation_integrity_failure'):
        allocate(tmp_path)


@pytest.mark.parametrize('damage',['oversized','noncanonical','fifo'])
def test_allocation_rejects_unsafe_record_storage(tmp_path,clock,damage):
    import os
    allocate(tmp_path);path,=tmp_path.glob('*.json')
    if damage=='oversized':path.write_bytes(b' '*4097)
    elif damage=='noncanonical':path.write_text(json.dumps(json.loads(path.read_bytes()),indent=2))
    else:path.unlink();os.mkfifo(path)
    with pytest.raises(ExecutionLimit,match='execution_allocation_integrity_failure'):allocate(tmp_path)


def test_running_allocation_rejects_clock_regression_without_resume(tmp_path,clock):
    allocation=allocate(tmp_path);allocation.check();clock['wall']-=10**9
    with pytest.raises(ExecutionLimit,match='execution_clock_regression'):allocation.check()


def test_sampled_worker_expiry_stays_spent_after_wall_clock_rollback(tmp_path, clock):
    allocation = allocate(tmp_path)
    frozen_deadline = allocation.wall_deadline_ns
    allocation.observe_wall(frozen_deadline + 10**9)

    clock['wall'] = frozen_deadline - 10**9
    with pytest.raises(ExecutionLimit, match='execution_clock_regression'):
        allocate(tmp_path)
    with pytest.raises(ExecutionLimit, match='execution_clock_regression'):
        allocation.check()

    clock['wall'] = frozen_deadline + 10**9
    resumed = allocate(tmp_path)
    assert resumed.wall_deadline_ns == frozen_deadline
    with pytest.raises(ExecutionLimit, match='execution_deadline_exceeded'):
        resumed.check()
