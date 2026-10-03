"""Assign physical identity before any filtering or normalization."""
from collections.abc import Iterator
import os
from pathlib import Path
import re
import stat

import pyarrow as pa
import pyarrow.parquet as pq

from fiscal_sentry.contracts.identity import canonical_id

LOCATORS = pa.schema([
    ('source_revision_id', pa.string()), ('row_group', pa.int64()),
    ('row_in_group', pa.int64()), ('physical_ordinal', pa.int64()),
    ('source_row_id', pa.string()),
])


def read_located_batches(path: Path, revision_id: str, *, batch_size: int = 65536) -> Iterator[pa.RecordBatch]:
    """Read an already verified, retained read-only revision in physical order.

    Missing/corrupt sources raise their I/O/Arrow errors; invalid contracts
    raise ValueError. Batch boundaries never participate in row identity.
    """
    if not isinstance(revision_id, str) or not re.fullmatch(r'[0-9a-f]{64}', revision_id):
        raise ValueError('A pinned revision identity is required')
    if type(batch_size) is not int or not 1 <= batch_size <= 1000000:
        raise ValueError('Batch size must be an integer between 1 and 1000000')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('Source must be a regular file')
        parquet = pq.ParquetFile(stream)
        names = parquet.schema_arrow.names
        if len(set(names)) != len(names) or set(names) & set(LOCATORS.names):
            raise ValueError('Source columns collide with physical locator fields')
        ordinal = 0
        for group in range(parquet.num_row_groups):
            within = 0
            for batch in parquet.iter_batches(batch_size=batch_size, row_groups=[group], use_threads=False):
                count = batch.num_rows
                values = [
                    pa.array([revision_id] * count, type=pa.string()),
                    pa.array([group] * count, type=pa.int64()),
                    pa.array(range(within, within + count), type=pa.int64()),
                    pa.array(range(ordinal, ordinal + count), type=pa.int64()),
                    pa.array([canonical_id('source_row', {'revision_id': revision_id,
                        'row_group': group, 'row_in_group': index})
                        for index in range(within, within + count)], type=pa.string()),
                ]
                schema = pa.schema(list(batch.schema) + list(LOCATORS), metadata=batch.schema.metadata)
                yield pa.RecordBatch.from_arrays(list(batch.columns) + values, schema=schema)
                within += count
                ordinal += count
