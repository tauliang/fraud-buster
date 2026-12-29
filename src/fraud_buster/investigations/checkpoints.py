"""Atomically retain completed investigation units under their exact input identities."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import stat
from typing import Literal
from uuid import uuid4

from pydantic import Field
from typing_extensions import Annotated

from fraud_buster.contracts.identity import canonical_id, canonical_json
from fraud_buster.investigations.contracts import Closed, Count, Hash
from fraud_buster.storage.artifacts import ArtifactManifest, verify_artifact


_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_READ_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
_MAX_RECORD_BYTES = 8 * 1024**2


class UnitKey(Closed):
    stage: Annotated[str, Field(min_length=1)]
    family: Annotated[str, Field(min_length=1)]
    month: str | None = None
    config_hash: Hash
    protocol_id: Hash
    predecessor_ids: Annotated[list[Hash], Field(min_length=1)]
    source_commit: Annotated[str, Field(pattern=r'^[0-9a-f]{40}$')]
    dependency_lock_hash: Hash
    model_lock_hash: Hash
    execution_policy_hash: Hash


class UnitResult(Closed):
    status: Literal['complete', 'unsupported', 'blocked']
    artifacts: dict[str, list[ArtifactManifest]]
    counts: dict[str, Count]


class UnitRecord(Closed):
    key: UnitKey
    result: UnitResult
    record_id: Hash


def execution_policy_id(settings):
    return canonical_id('investigation_execution_policy', {
        'threads': settings.get('threads', 4),
        'memory_mb': settings.get('memory_mb', 2048),
        'spill_mb': settings.get('spill_mb', 20480),
        'timeout_seconds': settings.get('timeout_seconds', 14400),
        'rss_bytes': 8 * 1024**3,
        'numerical_library_threads': 1,
    })


def _validated_key(key):
    parsed = UnitKey.model_validate(key).model_dump(mode='json')
    parsed['predecessor_ids'] = sorted(set(parsed['predecessor_ids']))
    return parsed


@contextmanager
def _directory(settings, *, create):
    root = os.open(Path(settings['build_root']), _DIR_FLAGS)
    name = 'investigation-checkpoints-v1'
    try:
        if create:
            try:
                os.mkdir(name, mode=0o700, dir_fd=root)
            except FileExistsError:
                pass
            os.fsync(root)
        try:
            directory = os.open(name, _DIR_FLAGS, dir_fd=root)
        except FileNotFoundError:
            yield None
            return
        try:
            yield directory
        finally:
            os.close(directory)
    finally:
        os.close(root)


def _verify_result(result, settings):
    for group in result['artifacts'].values():
        for artifact in group:
            if artifact['root'] != settings['artifact_root'] or not verify_artifact(artifact):
                raise ValueError('Checkpoint artifact integrity failed')


def _read(directory, name, key, settings):
    try:
        fd = os.open(name, _READ_FLAGS, dir_fd=directory)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('Checkpoint record must be a regular file')
        data = stream.read(_MAX_RECORD_BYTES + 1)
    if len(data) > _MAX_RECORD_BYTES:
        raise ValueError('Checkpoint record exceeds size budget')
    try:
        record = UnitRecord.model_validate(json.loads(data)).model_dump(mode='json')
    except ValueError as error:
        raise ValueError('Checkpoint record integrity failed') from error
    record_id = record.pop('record_id')
    if record['key'] != key or canonical_id('investigation_unit_record', record) != record_id:
        raise ValueError('Checkpoint record integrity failed')
    _verify_result(record['result'], settings)
    return record['result']


def load_unit(key, settings):
    """Return a verified unit, or None when this exact key was never committed."""
    key = _validated_key(key)
    name = canonical_id('investigation_unit_key', key) + '.json'
    with _directory(settings, create=False) as directory:
        return None if directory is None else _read(directory, name, key, settings)


def commit_unit(key, result, settings):
    """Verify and durably publish once. An incompatible writer cannot overwrite it."""
    key = _validated_key(key)
    result = UnitResult.model_validate(result).model_dump(mode='json')
    record = {'key': key, 'result': result}
    data = canonical_json(record | {'record_id': canonical_id('investigation_unit_record', record)})
    if len(data) > _MAX_RECORD_BYTES:
        raise ValueError('Checkpoint record exceeds size budget')
    _verify_result(result, settings)
    name = canonical_id('investigation_unit_key', key) + '.json'
    with _directory(settings, create=True) as directory:
        if directory is None:
            raise OSError('Checkpoint directory disappeared during publication')
        pending = '.pending-' + uuid4().hex
        fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(pending, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
            except FileExistsError:
                if _read(directory, name, key, settings) != result:
                    raise ValueError('Checkpoint result conflict') from None
            os.fsync(directory)
        finally:
            os.unlink(pending, dir_fd=directory)
        return result
