"""Isolated PostgreSQL, never a developer's case database."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import quote
from uuid import uuid4

import psycopg
from psycopg import sql
import pytest


@pytest.fixture(scope="session")
def postgres_url():
    configured = os.environ.get("FRAUD_BUSTER_TEST_DATABASE_URL")
    if configured:
        yield configured
        return
    if not shutil.which("initdb") or not shutil.which("pg_ctl"):
        pytest.fail("Install PostgreSQL binaries or supply an isolated FRAUD_BUSTER_TEST_DATABASE_URL")
    with tempfile.TemporaryDirectory(prefix="fs-pg-", dir="/tmp") as folder:
        root = Path(folder)
        data = root / "data"
        subprocess.run(["initdb", "-D", str(data), "-A", "trust", "-U", "postgres", "--locale=C", "--encoding=UTF8"],
                       check=True, capture_output=True, text=True)
        subprocess.run(["pg_ctl", "-D", str(data), "-l", str(root / "server.log"), "-o", f"-h '' -k {root}", "-w", "start"],
                       check=True, capture_output=True, text=True)
        try:
            # The intake settings require a URI. libpq decodes the socket
            # directory in the host field, keeping this cluster off TCP.
            yield f"postgresql://postgres@{quote(str(root), safe='')}/postgres"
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
from fraud_buster.contracts.identity import canonical_id, input_fingerprint
from fraud_buster.quality.ledger import build_ledger
from fraud_buster.quality.eligibility import evaluate_capability
from fraud_buster.storage.artifacts import commit_artifact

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

# Complete source -> typed facts -> dbt counts -> R001 fixtures for evidence/publication.
import json
from fraud_buster.curation.common import npi
from fraud_buster.curation.writer import write_typed_facts
from fraud_buster.features.monthly import build_count_features, artifact_path
from fraud_buster.detection.registry import resolve_rule
from fraud_buster.detection.batch import evaluate_rule_snapshot


def make_evidence_case(root, cells_per_month=1, minimum_lines=100):
    artifact_root=root/'artifacts'; artifact_root.mkdir(parents=True)
    build_root=root/'builds'; build_root.mkdir()
    servicing=[]
    for i in range(cells_per_month):
        stem=str(100000000+i)
        servicing.append(next(stem+str(d) for d in range(10) if npi(stem+str(d))[1]=='structurally_valid'))
    rows=[]
    for month,lines in enumerate([20,22,24,26,28,30,101,120,150,180],1):
        for provider in servicing:
            rows.append({'BILLING_PROVIDER_NPI_NUM':'1234567893','SERVICING_PROVIDER_NPI_NUM':provider,
                'HCPCS_CODE':'A0001','CLAIM_FROM_MONTH':f'2018-{month:02}',
                'TOTAL_PATIENTS':11,'TOTAL_CLAIM_LINES':lines,'TOTAL_PAID':float('nan')})
    staged=root/'original.parquet'; pq.write_table(pa.Table.from_pylist(rows),staged,row_group_size=64)
    raw=commit_artifact(staged,artifact_root,hashlib.sha256(staged.read_bytes()).hexdigest())
    adapter=json.loads(Path('config/adapters/hcpcs.v1.json').read_text())
    adapter['pinned_artifact_sha256']=raw['sha256']
    revision=canonical_id('dataset_revision',{'dataset_id':adapter['dataset_id'],'artifact_hash':raw['sha256']})
    normalization={'version':'synthetic-v1'}
    typed=write_typed_facts(artifact_path(raw),revision,'hcpcs',adapter,normalization,artifact_root)
    facts=typed['artifact']; qualified=pq.read_table(artifact_path(facts)).to_pylist()
    scope={'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','revision_ids':[revision],'cohort':'fictional'}
    quality={'version':'quality-v1','scope':scope,'minimum_lines':11,'minimum_beneficiaries':11,'suppression_basis':'synthetic'}
    ledger=build_ledger(qualified,'count_history',quality)
    capability=evaluate_capability('count_history',{'ledger':ledger},{'version':'decision-v1','expected_scope':scope})
    data={'contract_version':1,'facts':facts,'quality_policy':quality,'ledger':ledger,'capability':capability,'foundation_checks':{'contract':'passed'}}
    feature_context=context_for(data,root)
    features=build_count_features(data,feature_context)
    rule=resolve_rule('R001',{'implementation_commit':'c'*40,'minimum_lines':minimum_lines})
    batch_context={'feature_context':feature_context,'feature_manifest_hash':canonical_id('feature_manifest',features),
        'rule':rule,'capability':capability,'quality_ledger':ledger}
    evaluation=evaluate_rule_snapshot(features,batch_context)
    assert evaluation['outcome'] in ('completed_with_signals','completed_without_signals')
    context={'feature_manifest':features,'batch_context':batch_context,'count_input':data,
        'sources':[{'revision_id':revision,'artifact':raw,'adapter':adapter,'normalization_policy':normalization}],
        'artifact_root':str(artifact_root),'build_root':str(build_root),'preview_limit':1000}
    return {'context':context,'evaluation':evaluation,'candidate':next((c for c in evaluation['candidates'] if c['end_month']=='2018-09'),None)}


@pytest.fixture(scope='module')
def evidence_case(tmp_path_factory):
    return make_evidence_case(tmp_path_factory.mktemp('evidence'))


@pytest.fixture(scope='module')
def large_evidence_case(tmp_path_factory):
    return make_evidence_case(tmp_path_factory.mktemp('large-evidence'),cells_per_month=120)

from investigation_fixture import investigation_env,investigation_chain
