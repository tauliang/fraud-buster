from concurrent.futures import ThreadPoolExecutor
import os
from threading import Barrier

import pytest

from fraud_buster.investigations.io import store_json
from fraud_buster.storage.mounts import artifact_path


def checkpoint_fixture(tmp_path):
    builds = tmp_path / 'build'
    builds.mkdir()
    objects = tmp_path / 'artifacts'
    objects.mkdir()
    settings = {'build_root': str(builds), 'artifact_root': str(objects)}
    key = {
        'stage': 'scores',
        'family': 'code:A0001',
        'config_hash': 'a' * 64,
        'protocol_id': 'b' * 64,
        'predecessor_ids': ['c' * 64],
        'source_commit': 'd' * 40,
        'dependency_lock_hash': 'e' * 64,
        'model_lock_hash': 'f' * 64,
        'execution_policy_hash': '0' * 64,
    }
    return settings, key


def result_with_artifact(settings):
    artifact = store_json({'scored': 150}, settings)
    return {'status': 'complete', 'artifacts': {'scores': [artifact]}, 'counts': {'scored': 150}}


def test_checkpoint_is_exactly_scoped_and_verifies_immutable_output(tmp_path):
    from fraud_buster.investigations.checkpoints import commit_unit, load_unit

    settings, key = checkpoint_fixture(tmp_path)
    result = result_with_artifact(settings)
    assert load_unit(key, settings) is None
    assert commit_unit(key, result, settings) == load_unit(key, settings) == result
    assert commit_unit(key, result, settings) == result
    for patch in (
        {'predecessor_ids': ['1' * 64]}, {'model_lock_hash': '1' * 64}, {'config_hash': '1' * 64},
        {'protocol_id': '1' * 64}, {'dependency_lock_hash': '1' * 64},
        {'source_commit': '1' * 40}, {'execution_policy_hash': '1' * 64},
    ):
        assert load_unit(key | patch, settings) is None
    path = artifact_path(result['artifacts']['scores'][0])
    path.chmod(0o600)
    path.write_bytes(b'corrupt')
    with pytest.raises(ValueError, match='artifact integrity'):
        load_unit(key, settings)
    with pytest.raises(ValueError, match='artifact integrity'):
        commit_unit(key | {'family': 'new'}, result, settings)


def test_checkpoint_uses_closed_schema_and_detects_damaged_record(tmp_path):
    from fraud_buster.investigations.checkpoints import commit_unit, load_unit

    settings, key = checkpoint_fixture(tmp_path)
    result = result_with_artifact(settings)
    with pytest.raises(ValueError):
        commit_unit(key | {'unexpected': 'value'}, result, settings)
    with pytest.raises(ValueError):
        commit_unit(key, result | {'counts': {'scored': -1}}, settings)
    with pytest.raises(ValueError):
        commit_unit(key, result | {'counts': {'scored': 150.0}}, settings)
    commit_unit(key, result, settings)
    record, = list((tmp_path / 'build').rglob('*.json'))
    record.write_bytes(record.read_bytes().replace(b'"scored":150', b'"scored":149'))
    with pytest.raises(ValueError, match='record integrity'):
        load_unit(key, settings)


def test_concurrent_conflicting_checkpoint_writers_publish_only_one_result(tmp_path):
    from fraud_buster.investigations.checkpoints import commit_unit, load_unit

    settings, key = checkpoint_fixture(tmp_path)
    result = result_with_artifact(settings)
    results = [result, result | {'counts': {'scored': 151}}]
    barrier = Barrier(2)

    def write(candidate):
        barrier.wait(timeout=10)
        try:
            return commit_unit(key, candidate, settings)
        except ValueError as error:
            assert 'Checkpoint result conflict' in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(write, results))
    assert outcomes.count(None) == 1
    assert load_unit(key, settings) == next(result for result in outcomes if result is not None)
    assert len(list((tmp_path / 'build').rglob('*'))) == 2


@pytest.mark.parametrize('damage', ['fifo', 'oversized', 'malformed'])
def test_untrusted_checkpoint_records_are_rejected_without_blocking(tmp_path, damage):
    from fraud_buster.investigations.checkpoints import commit_unit, load_unit

    settings, key = checkpoint_fixture(tmp_path)
    commit_unit(key, result_with_artifact(settings), settings)
    record, = (tmp_path / 'build').rglob('*.json')
    if damage == 'fifo':
        record.unlink()
        os.mkfifo(record)
        expected = 'regular file'
    elif damage == 'oversized':
        record.write_bytes(b' ' * (8 * 1024**2 + 1))
        expected = 'size budget'
    else:
        record.write_bytes(b'{broken')
        expected = 'record integrity'
    with pytest.raises(ValueError, match=expected):
        load_unit(key, settings)
