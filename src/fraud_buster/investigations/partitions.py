"""Partition complete visible grains; never split duplicate resolution by row batch."""
from pathlib import Path
import pyarrow.parquet as pq
from fraud_buster.investigations.io import literal,copy_table


def leaves(db,path,root,budget,depth=2):
    files=sorted(Path(path).glob('**/*.parquet')) if Path(path).is_dir() else [Path(path)]
    count=sum(pq.read_metadata(p).num_rows for p in files)
    source='read_parquet(['+','.join(literal(p) for p in files)+'])'
    if count<=budget:
        yield source,count
        return
    groups=db.execute(f'SELECT count(DISTINCT grain_id) FROM {source}').fetchone()[0]
    if groups==1 or depth>=64:raise ValueError('Unsplittable grain exceeds partition row budget')
    sub=Path(root)/f'split-{depth}-{len(list(Path(root).iterdir()))}';sub.mkdir()
    db.execute(f'''COPY (SELECT * EXCLUDE(bucket),substr(grain_id,{depth+1},1) AS bucket FROM {source})
        TO {literal(sub)} (FORMAT PARQUET,PARTITION_BY(bucket),COMPRESSION ZSTD,ROW_GROUP_SIZE 65536)''')
    for child in sorted(sub.glob('bucket=*')):yield from leaves(db,child,root,budget,depth+1)
