"""Isolated PostgreSQL, never a developer's case database."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import uuid4

import psycopg
from psycopg import sql
import pytest


@pytest.fixture(scope="session")
def postgres_url():
    configured = os.environ.get("FISCAL_TEST_DATABASE_URL")
    if configured:
        yield configured
        return
    if not shutil.which("initdb") or not shutil.which("pg_ctl"):
        pytest.fail("Install PostgreSQL binaries or supply an isolated FISCAL_TEST_DATABASE_URL")
    with tempfile.TemporaryDirectory(prefix="fs-pg-", dir="/tmp") as folder:
        root = Path(folder)
        data = root / "data"
        subprocess.run(["initdb", "-D", str(data), "-A", "trust", "-U", "postgres", "--locale=C", "--encoding=UTF8"],
                       check=True, capture_output=True, text=True)
        subprocess.run(["pg_ctl", "-D", str(data), "-l", str(root / "server.log"), "-o", f"-h '' -k {root}", "-w", "start"],
                       check=True, capture_output=True, text=True)
        try:
            yield f"host={root} dbname=postgres user=postgres"
        finally:
            subprocess.run(["pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop"], check=True, capture_output=True)


@pytest.fixture
def db(postgres_url):
    schema = "test_" + uuid4().hex
    with psycopg.connect(postgres_url, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            with connection.transaction():
                for migration in sorted(Path('migrations').glob('*.sql')):
                    connection.execute(migration.read_text())
            yield connection
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))

# Shared synthetic count cohort for feature and pipeline acceptance fixtures.
from datetime import date
import hashlib
import pyarrow as pa
import pyarrow.parquet as pq
from fiscal_sentry.contracts.identity import canonical_id, input_fingerprint
from fiscal_sentry.quality.ledger import build_ledger
from fiscal_sentry.quality.eligibility import evaluate_capability
from fiscal_sentry.storage.artifacts import commit_artifact

@pytest.fixture
def sparse_month_input(tmp_path):
    artifact_root=tmp_path/'artifacts'
    artifact_root.mkdir()
    rows=[]
    for i,(servicing,lines) in enumerate([('1234567893',12),('1999999984',18)]):
        rows.append({'source_revision_id':'a'*64,'row_group':0,'row_in_group':i,'physical_ordinal':i,
            'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':i}),
            'dataset':'hcpcs','program':'Medicaid','policy_hash':'b'*64,'flags':[],
            'billing_npi_raw':'1234567893','billing_npi':'1234567893',
            'servicing_npi_raw':servicing,'servicing_npi':servicing,'hcpcs':'A0001',
            'service_month':date(2018,1,1),'released_lines':lines,'beneficiaries':11,'amount_status':'nonfinite'})
    # Ordinary invalid count excluded, without a suppressed released count.
    rows.append(rows[0] | {'row_in_group':2,'physical_ordinal':2,'hcpcs':'A0002','released_lines':None,
        'source_row_id':canonical_id('source_row',{'revision_id':'a'*64,'row_group':0,'row_in_group':2})})
    path=tmp_path/'facts.parquet'
    pq.write_table(pa.Table.from_pylist(rows),path)
    artifact=commit_artifact(path,artifact_root,hashlib.sha256(path.read_bytes()).hexdigest())
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':['a'*64],'cohort':'fictional'}
    policy={'version':'quality-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,
        'suppression_basis':'synthetic'}
    ledger=build_ledger(rows,'count_history',policy)
    decision=evaluate_capability('count_history',{'ledger':ledger},{'version':'decision-v1','expected_scope':scope})
    return {'contract_version':1,'facts':artifact,'quality_policy':policy,'ledger':ledger,'capability':decision,
        'foundation_checks':{'contract':'passed'}}


def context_for(data,tmp_path,**changes):
    root=tmp_path/'builds'
    root.mkdir(exist_ok=True)
    artifact_root=tmp_path/'artifacts'
    artifact_root.mkdir(exist_ok=True)
    semantic={'revision_ids':data['ledger']['scope']['revision_ids'],'reference_ids':[],
        'transform_commit':'c'*40,'policy_hashes':sorted([data['ledger']['policy_hash'],data['capability']['policy_hash']]),
        'config_hashes':['d'*64],'dependency_lock_hash':'e'*64,'runtime_version':'3.12.14',
        'input_ids':sorted([data['facts']['sha256'],data['ledger']['ledger_id'],data['capability']['decision_id']])}
    return semantic | {'run_id':str(uuid4()),'attempt':1,'fingerprint':input_fingerprint(semantic),
        'snapshot_id':input_fingerprint(semantic),'build_root':str(root),'artifact_root':str(artifact_root),
        'owner_token':str(uuid4()),'resource_limits':{'threads':4,'memory_mb':256,'spill_mb':256,
        'timeout_seconds':120}} | changes


@pytest.fixture
def run_context(sparse_month_input,tmp_path):
    return context_for(sparse_month_input,tmp_path)
