import hashlib,json
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fraud_scout.investigations.protocol import freeze_protocol


@pytest.fixture
def investigation_env(tmp_path):
    settings={k:str(tmp_path/k) for k in ('raw_root','build_root','artifact_root','reference_root')}
    for v in settings.values():Path(v).mkdir()
    rows=[]
    for provider in ('1234567893','1000000004'):
        for month in range(1,10):
            rows.append(dict(BILLING_PROVIDER_NPI_NUM=provider,SERVICING_PROVIDER_NPI_NUM='1999999984',
                HCPCS_CODE='A0001',CLAIM_FROM_MONTH=f'2018-{month:02}',TOTAL_PATIENTS=12,
                TOTAL_CLAIM_LINES=20 if month<=6 or provider=='1000000004' else 120,TOTAL_PAID=float('nan')))
    def prepare(data=None,**patch):
        data=rows if data is None else data
        path=Path(settings['raw_root'])/'source.parquet';pq.write_table(pa.Table.from_pylist(data),path,row_group_size=7)
        family=Path(settings['reference_root'])/'family.json'
        family.write_text(json.dumps({'version':1,'status':'qualified','families':[{'code':'A0001','family':'test_family','start':'2010-01','end':None}]}))
        cfg=dict(version=1,as_of='2026-10-20',transform_commit='a'*40,dependency_lock_hash='b'*64,buckets=2,
            sources=[dict(key='hcpcs',filename=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size,rows=len(data))],
            references=[dict(kind='family',filename=family.name,sha256=hashlib.sha256(family.read_bytes()).hexdigest(),known_at='2010-01-01')])|patch
        return freeze_protocol(cfg,settings)
    return {'settings':settings,'rows':rows,'prepare':prepare,'protocol':prepare()}
