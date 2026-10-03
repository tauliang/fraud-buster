"""Catch lost duplicates, batch-dependent locators and fabricated provenance."""
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fiscal_sentry.curation.reader import read_located_batches

REVISION = "a" * 64


def collect(batches):
    return [row for batch in batches for row in batch.to_pylist()]


@pytest.fixture
def two_group_file(tmp_path):
    path = tmp_path / "two.parquet"
    pq.write_table(pa.table({"payload": ["same", "same"]}), path, row_group_size=1)
    return path


def test_identical_rows_keep_distinct_locators(two_group_file):
    rows = collect(read_located_batches(two_group_file, REVISION))
    assert len({row['source_row_id'] for row in rows}) == 2
    assert rows[0]['payload'] == rows[1]['payload'] == "same"
    assert [(r['row_group'], r['row_in_group'], r['physical_ordinal']) for r in rows] == [(0, 0, 0), (1, 0, 1)]


def test_batch_size_and_retry_invariance(tmp_path):
    path = tmp_path / "many.parquet"
    pq.write_table(pa.table({"payload": list(range(7))}), path, row_group_size=3)
    small = collect(read_located_batches(path, REVISION, batch_size=1))
    assert small == collect(read_located_batches(path, REVISION, batch_size=2))
    assert small == collect(read_located_batches(path, REVISION))
    assert [(r['row_group'], r['row_in_group']) for r in small] == [(0,0),(0,1),(0,2),(1,0),(1,1),(1,2),(2,0)]
    assert [r['physical_ordinal'] for r in small] == list(range(7))


def test_empty_groups_do_not_shift_coordinates(tmp_path):
    path = tmp_path / "empty.parquet"
    schema = pa.schema([('payload', pa.string())])
    with pq.ParquetWriter(path, schema) as writer:
        writer.write_table(pa.Table.from_pylist([], schema=schema))
        writer.write_table(pa.table({'payload': ['one']}))
        writer.write_table(pa.Table.from_pylist([], schema=schema))
    rows = collect(read_located_batches(path, REVISION))
    assert [(r['row_group'], r['row_in_group'], r['physical_ordinal']) for r in rows] == [(1,0,0)]


def test_empty_source(tmp_path):
    path = tmp_path / 'empty.parquet'
    pq.write_table(pa.table({'payload': pa.array([], type=pa.string())}), path)
    assert collect(read_located_batches(path, REVISION)) == []


@pytest.mark.parametrize('revision', ['', 'latest', None, 'a'*63])
def test_invalid_or_missing_input(two_group_file, revision):
    with pytest.raises(ValueError):
        collect(read_located_batches(two_group_file, revision))


@pytest.mark.parametrize('size', [0, -1, True, 1.5, 1000001])
def test_invalid_batch_bound(two_group_file, size):
    with pytest.raises(ValueError):
        collect(read_located_batches(two_group_file, REVISION, batch_size=size))


def test_scope_and_provenance(tmp_path):
    path = tmp_path / 'scope.parquet'
    table = pa.table({'dataset': ['ndc'], 'program': ['Medicaid'], 'provider_role': ['prescribing']})
    pq.write_table(table.replace_schema_metadata({b'source': b'pinned'}), path)
    batches = list(read_located_batches(path, REVISION))
    row = batches[0].to_pylist()[0]
    assert (row['dataset'], row['program'], row['provider_role'], row['source_revision_id']) == ('ndc','Medicaid','prescribing',REVISION)
    assert batches[0].schema.metadata[b'source'] == b'pinned'
    changed = collect(read_located_batches(path, 'b'*64))
    assert changed[0]['source_row_id'] != row['source_row_id']


def test_reserved_columns_are_rejected(tmp_path):
    path = tmp_path / 'collision.parquet'
    pq.write_table(pa.table({'source_row_id': ['publisher-value']}), path)
    with pytest.raises(ValueError):
        collect(read_located_batches(path, REVISION))


def test_unavailable_or_corrupt_source_is_visible(tmp_path):
    with pytest.raises(FileNotFoundError):
        collect(read_located_batches(tmp_path/'missing', REVISION))
    corrupt = tmp_path/'corrupt'
    corrupt.write_bytes(b'not parquet')
    with pytest.raises(pa.ArrowInvalid):
        collect(read_located_batches(corrupt, REVISION))


def test_symlink_source_is_rejected(two_group_file, tmp_path):
    link = tmp_path/'link'
    link.symlink_to(two_group_file)
    with pytest.raises(OSError):
        collect(read_located_batches(link, REVISION))
