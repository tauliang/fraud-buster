"""Standalone source includes unrelated leading rows and multiple publisher row groups."""
import hashlib
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.detection.registry import resolve_rule

@pytest.fixture
def provider_input(tmp_path):
    source=tmp_path/'original.parquet'; root=tmp_path/'artifacts';root.mkdir()
    rows=[dict(BILLING_PROVIDER_NPI_NUM='1999999984',SERVICING_PROVIDER_NPI_NUM='1999999984',HCPCS_CODE='A0001',CLAIM_FROM_MONTH='2018-01',TOTAL_CLAIM_LINES=13,TOTAL_PATIENTS=17)]
    counts=[20,22,24,26,28,30,101,120,150]
    rows.extend(dict(BILLING_PROVIDER_NPI_NUM='1234567893',SERVICING_PROVIDER_NPI_NUM='1999999984',HCPCS_CODE='A0001',CLAIM_FROM_MONTH=f'2018-{i:02}',TOTAL_CLAIM_LINES=n,TOTAL_PATIENTS=17) for i,n in enumerate(counts,1))
    pq.write_table(pa.Table.from_pylist(rows),source,row_group_size=3)
    digest=hashlib.sha256(source.read_bytes()).hexdigest();revision=canonical_id('dataset_revision',dict(dataset_id='medicaid-provider-spending',artifact_hash=digest))
    locators=[dict(source_revision_id=revision,physical_ordinal=i,row_group=i//3,row_in_group=i%3,source_row_id=canonical_id('source_row',dict(revision_id=revision,row_group=i//3,row_in_group=i%3))) for i in range(1,10)]
    scope=dict(dataset='hcpcs',program='Medicaid',provider_role='billing',cohort='fictional',revision_ids=[revision])
    return dict(source=dict(root=str(tmp_path),uri=source.as_uri(),sha256=digest,bytes=source.stat().st_size,dataset_id='medicaid-provider-spending',revision_id=revision),locators=locators,subject=dict(npi='1234567893',role='billing',program='Medicaid',code='A0001'),scope=scope,end_month='2018-09',monthly_counts={f'2018-{i:02}':n for i,n in enumerate(counts,1)},rule=resolve_rule('R001',dict(implementation_commit='c'*40,minimum_lines=100)),hypothesis='Persistent released-line growth needs source review',coverage=dict(source='complete_declared_provider_code_window'),limitations=['National aggregates do not establish payer state'],artifact_root=root)
