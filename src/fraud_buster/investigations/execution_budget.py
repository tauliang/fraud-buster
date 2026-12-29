"""Freeze the campaign's wall allocation under the external build lock."""
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile
import time
from typing import Literal

from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.investigations.checkpoints import execution_policy_id
from fraud_buster.investigations.contracts import Closed, Hash, Positive
from fraud_buster.investigations.execution import ExecutionLimit


_NANOSECONDS = 10**9
_RECORD_TYPE = 'investigation_execution_allocation'


class AllocationRecord(Closed):
    version: Literal[1]
    protocol_id: Hash
    scope_id: Hash
    execution_policy_hash: Hash
    started_wall_ns: Positive
    deadline_wall_ns: Positive
    last_seen_wall_ns: Positive
    record_id: Hash


class ExecutionBudget:
    """One allocation per scope. The caller holds the exclusive build lock."""

    @classmethod
    def open(cls, settings, protocol_id, scope_id, attempt_started):
        path = Path(settings['build_root']) / f'execution-allocation-{scope_id}.json'
        identity = dict(version=1, protocol_id=protocol_id, scope_id=scope_id,
                        execution_policy_hash=execution_policy_id(settings))
        duration = settings.get('timeout_seconds', 14_400) * _NANOSECONDS
        monotonic_now = time.monotonic()
        wall_now = time.time_ns()
        try:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except FileNotFoundError:
                record = identity | dict(started_wall_ns=wall_now, deadline_wall_ns=wall_now + duration,
                                         last_seen_wall_ns=wall_now)
                _write_record(path, record)
            else:
                with os.fdopen(fd, 'rb') as stream:
                    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                        raise ValueError('Allocation must be a regular file')
                    data = stream.read(4097)
                if len(data) > 4096:
                    raise ValueError('Allocation record exceeds size limit')
                parsed = AllocationRecord.model_validate_json(data).model_dump()
                if canonical_json(parsed) != data:
                    raise ValueError('Allocation record is not canonical')
                record_id = parsed.pop('record_id')
                record = parsed
                if (record_id != canonical_id(_RECORD_TYPE, record)
                        or any(record[k] != value for k, value in identity.items())
                        or record['deadline_wall_ns'] - record['started_wall_ns'] != duration
                        or record['last_seen_wall_ns'] < record['started_wall_ns']):
                    raise ValueError('Allocation identity or chronology differs')
        except (OSError, ValueError) as error:
            raise ExecutionLimit('execution_allocation_integrity_failure') from error
        if wall_now < record['last_seen_wall_ns']:
            raise ExecutionLimit('execution_clock_regression')
        deadline = monotonic_now + (record['deadline_wall_ns'] - wall_now) / _NANOSECONDS
        return cls(path, record, attempt_started, deadline)

    def __init__(self, path, record, attempt_started, deadline):
        self.path = path
        self.record = record
        self.attempt_started = attempt_started
        self.deadline = deadline

    @property
    def started_wall_ns(self):
        return self.record['started_wall_ns']

    @property
    def wall_deadline_ns(self):
        return self.record['deadline_wall_ns']

    def observe_wall(self, wall_now):
        previous = self.record['last_seen_wall_ns']
        if wall_now < previous:
            raise ExecutionLimit('execution_clock_regression')
        if wall_now > previous:
            self.record['last_seen_wall_ns'] = wall_now
            try:
                _write_record(self.path, self.record)
            except OSError as error:
                raise ExecutionLimit('execution_allocation_integrity_failure') from error

    def check(self):
        monotonic_now = time.monotonic()
        wall_now = time.time_ns()
        self.observe_wall(wall_now)
        remaining = (self.wall_deadline_ns - wall_now) / _NANOSECONDS
        self.deadline = min(self.deadline, monotonic_now + remaining)
        if wall_now >= self.wall_deadline_ns or time.monotonic() >= self.deadline:
            raise ExecutionLimit('execution_deadline_exceeded')
        return self.deadline

    def measurements(self):
        return elapsed_measurements(self.attempt_started, self.started_wall_ns)


def elapsed_measurements(attempt_started, started_wall_ns):
    return dict(campaign_elapsed_seconds=time.monotonic() - attempt_started,
                allocation_wall_elapsed_seconds=max(0, time.time_ns() - started_wall_ns) / _NANOSECONDS)


def _write_record(path, record):
    envelope = record | {'record_id': canonical_id(_RECORD_TYPE, record)}
    AllocationRecord.model_validate(envelope)
    with NamedTemporaryFile(dir=path.parent, prefix='.allocation-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(canonical_json(envelope))
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            temporary.unlink(missing_ok=True)
