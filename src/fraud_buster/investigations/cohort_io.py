"""Complete partition sources for the family-scoped investigation stages."""
from collections import defaultdict

import pyarrow.parquet as pq

from fraud_buster.investigations.io import parquet_sql
from fraud_buster.storage.mounts import artifact_path


def family_sources(db, partitions):
    """Read only the family column once per partition and retain every match."""
    inventory = defaultdict(list)
    first_schema = None
    mixed_schemas = False
    for artifact in partitions:
        schema = pq.read_schema(artifact_path(artifact))
        if 'family' not in schema.names:
            raise ValueError('Cohort partition is missing its family column')
        if first_schema is None:
            first_schema = schema
        elif not schema.equals(first_schema):
            mixed_schemas = True
        cursor = db.execute(f'SELECT DISTINCT family FROM {parquet_sql([artifact])}')
        if cursor.description[0][1] != 'VARCHAR':
            raise ValueError('Cohort partition family must be text')
        for (family,) in cursor.fetchall():
            if not family:
                raise ValueError('Cohort partition has an invalid family')
            inventory[family].append(artifact)

    sources = {family: parquet_sql(parts) for family, parts in inventory.items()}
    if mixed_schemas:
        # Imported partitions can differ. Materialize the full union's column order
        # and types, without reading its rows or replanning it for every cohort.
        db.execute(f'CREATE TEMP TABLE cohort_union_schema AS SELECT * FROM {parquet_sql(partitions)} WHERE FALSE')
        sources = {
            family: f'(SELECT * FROM cohort_union_schema UNION ALL BY NAME SELECT * FROM {source})'
            for family, source in sources.items()
        }
    return sources
