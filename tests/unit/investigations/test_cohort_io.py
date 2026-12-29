import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from fraud_buster.investigations.cohort_io import family_sources
from fraud_buster.investigations.io import store


@pytest.fixture
def parquet_artifact(tmp_path):
    root = tmp_path / 'artifacts'
    root.mkdir()

    def write(name, columns):
        path = tmp_path / name
        pq.write_table(pa.table(columns), path)
        return store(path, str(root))

    return write


@pytest.mark.parametrize(('columns', 'message'), [
    ({'observation_id': ['a']}, 'missing its family column'),
    ({'family': [1]}, 'family must be text'),
    ({'family': ['valid', None]}, 'invalid family'),
    ({'family': ['']}, 'invalid family'),
])
def test_partition_inventory_refuses_invalid_families(parquet_artifact, columns, message):
    artifact = parquet_artifact('invalid.parquet', columns)
    with duckdb.connect() as db, pytest.raises(ValueError, match=message):
        family_sources(db, [artifact])


def test_inventory_scans_each_family_column_once_and_keeps_all_matching_files(parquet_artifact):
    a = parquet_artifact('a.parquet', {'family':['shared','shared','private']})
    b = parquet_artifact('b.parquet', {'family':['shared']})
    empty = parquet_artifact('empty.parquet', {'family':pa.array([],type=pa.string())})
    inventory_queries = []

    with duckdb.connect() as db:
        class Trace:
            def execute(self, query):
                inventory_queries.append(query)
                return db.execute(query)

        sources = family_sources(Trace(), [a,b,empty])
        assert db.execute(f"SELECT family FROM {sources['shared']} ORDER BY family").fetchall() == [
            ('private',), ('shared',), ('shared',), ('shared',),
        ]

    assert sources.keys() == {'shared','private'}
    assert len(inventory_queries) == 3
    for query, artifact in zip(inventory_queries, [a,b,empty], strict=True):
        assert query.startswith('SELECT DISTINCT family FROM')
        assert artifact['sha256'] in query
