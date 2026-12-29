import json
from pathlib import Path
from uuid import uuid4
import pytest
from fraud_buster.investigations.evidence import package_clusters
from fraud_buster.investigations.publication import publish_clusters
from fraud_buster.cases.cluster_cases import create_cluster_case
from fraud_buster.cases.service import get_case
from fraud_buster.cases.commands import apply_command
from fraud_buster.cases.exports import request_export,download_export
from fraud_buster.cases.export_worker import run_export
from fraud_buster.contracts.errors import Forbidden,IdempotencyConflict


from investigation_fixture import cluster_setup


def cmd(db,case,actor,kind,**params):
    return apply_command(db,case['case_id'],actor,dict(command_id=str(uuid4()),type=kind,expected_version=case['version'],reason='Synthetic review rationale',
        evidence_refs=[r['bundle_id'] for r in case['cluster_refs']],parameters=params))


def test_ml_only_cluster_creates_case_without_fake_signal_id(db,investigation_chain):
    snapshot,actor=cluster_setup(db,investigation_chain);body=dict(cluster_snapshot_id=snapshot,title='Observed activity investigation')
    c=create_cluster_case(db,actor,'create',body)
    assert c['signals']==[]
    assert c['cluster_refs'][0]['snapshot_id']==snapshot
    assert c==create_cluster_case(db,actor,'create',body)
    with pytest.raises(IdempotencyConflict):create_cluster_case(db,actor,'create',body|{'title':'Changed'})
    with pytest.raises(Forbidden):get_case(db,c['case_id'],actor|{'data_scopes':actor['data_scopes'][:1]})


def test_case_review_and_export_pin_old_cluster_after_rescore(db,investigation_chain):
    snapshot,actor=cluster_setup(db,investigation_chain);c=create_cluster_case(db,actor,'review',dict(cluster_snapshot_id=snapshot,title='Review'))
    c=cmd(db,c,actor,'triage');c=cmd(db,c,actor,'start_review');c=cmd(db,c,actor,'request_external_readiness',conclusion='Potential concern requires further evidence')
    reviewer=actor|dict(sub='reviewer',roles=['reviewer'])
    c=cmd(db,c,reviewer,'approve_readiness',basis_hash=c['approval_basis_hash'])
    assert c['state']=='ready_for_external_review'
    job=request_export(db,c['case_id'],actor,c['version']);root=Path(investigation_chain[0]['settings']['artifact_root'])
    assert run_export(db,job['job_id'],root)['state']=='complete'
    c=cmd(db,c,actor,'add_note',note='New information after pinned export')
    assert c['approval_basis_hash'] is None
    exported=json.loads(download_export(db,job['job_id'],actor))
    assert exported['case']['cluster_refs'][0]['snapshot_id']==snapshot
    assert exported['cluster_dossiers'][0]['assessment']['status']=='provisional'
    assert exported['source_references'] and 'file://' not in json.dumps(exported)


def test_member_review_uses_authenticated_events_and_attestation(db,investigation_chain,monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    from fraud_buster.cases.cluster_cases import attest_cluster_reviews
    from fraud_buster.investigations.assessment import authenticated_reviews
    from fraud_buster.investigations.io import parquet_sql
    import duckdb
    snapshot,actor=cluster_setup(db,investigation_chain);c=create_cluster_case(db,actor,'assess',dict(cluster_snapshot_id=snapshot,title='Review'))
    c=cmd(db,c,actor,'triage');c=cmd(db,c,actor,'start_review');bundle=c['cluster_refs'][0]['bundle']
    with duckdb.connect() as reader:row_id=reader.execute(f"SELECT source_row_id FROM {parquet_sql([bundle['row_map']])} WHERE billing_npi='1234567893' AND service_month=? LIMIT 1",[bundle['assessment']['scope']['service_month']]).fetchone()[0]
    params=dict(snapshot_id=snapshot,member_npi='1234567893',mechanism='Needs independent evidence',benign_checks=['Checked role and period'],source_observation_ids=[row_id],fact_ids=[],disposition='unresolved',review_seconds=10)
    c=cmd(db,c,actor,'record_cluster_assessment',**params)
    reviewer=actor|dict(sub='reviewer',roles=['reviewer'])
    c=cmd(db,c,reviewer,'record_cluster_assessment',**params)
    assert len(c['cluster_assessments'])==2
    with pytest.raises(ValueError):cmd(db,c,actor,'record_cluster_assessment',**(params|dict(disposition='supported_concern',independent_corroboration=True)))
    key=Ed25519PrivateKey.generate()
    monkeypatch.setenv('FRAUD_BUSTER_REVIEW_PRIVATE_KEY',key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode())
    monkeypatch.setenv('FRAUD_BUSTER_REVIEW_PUBLIC_KEY',key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode())
    token=attest_cluster_reviews(db,c['case_id'],reviewer,c['cluster_refs'][0]['cluster_id'])
    # Unresolved records survive authentication so they can supersede prior concerns.
    review_date=db.execute('SELECT max(occurred_at)::date FROM review_event WHERE case_id=%s',(c['case_id'],)).fetchone()[0]
    decisions=authenticated_reviews(token,c['cluster_refs'][0]['cluster_id'],review_date.isoformat())
    from datetime import timedelta
    assert authenticated_reviews(token,c['cluster_refs'][0]['cluster_id'],(review_date-timedelta(days=1)).isoformat())==[]
    assert len(decisions)==2 and all(r['disposition']=='unresolved' for r in decisions)
    with pytest.raises(Forbidden):attest_cluster_reviews(db,c['case_id'],actor,c['cluster_refs'][0]['cluster_id'])


def test_readiness_and_export_reject_same_size_changed_cluster_evidence(db,investigation_chain):
    from fraud_buster.cases.cluster_cases import verify_cluster_refs
    from fraud_buster.storage.mounts import artifact_path
    snapshot,actor=cluster_setup(db,investigation_chain);c=create_cluster_case(db,actor,'integrity',dict(cluster_snapshot_id=snapshot,title='Integrity'))
    source=c['cluster_refs'][0]['bundle']['sources'][0];path=artifact_path(source);original=path.read_bytes();path.chmod(0o600)
    try:
        path.write_bytes(b'X'+original[1:])
        assert not verify_cluster_refs(c)
        job=request_export(db,c['case_id'],actor,c['version'])
        assert run_export(db,job['job_id'],Path(investigation_chain[0]['settings']['artifact_root']))['state']=='failed'
    finally:path.write_bytes(original);path.chmod(0o444)


def test_campaign_review_attestation_is_bound_to_frozen_workload(db,investigation_env,monkeypatch):
    from investigation_fixture import build_investigation_chain
    from fraud_buster.cases.cluster_cases import attest_campaign_reviews
    from fraud_buster.investigations.assessment import authenticated_reviews
    from fraud_buster.investigations.io import parquet_sql,load_json
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    import duckdb
    e=investigation_env;e['protocol']=e['prepare']([r|dict(CLAIM_FROM_MONTH=r['CLAIM_FROM_MONTH'].replace('2018','2022')) for r in e['rows']])
    chain=build_investigation_chain(e);snapshot,actor=cluster_setup(db,chain)
    c=create_cluster_case(db,actor,'frozen-evaluation',dict(cluster_snapshot_id=snapshot,title='Workload'));c=cmd(db,c,actor,'triage');c=cmd(db,c,actor,'start_review')
    bundle=c['cluster_refs'][0]['bundle']
    with duckdb.connect() as reader:row_id=reader.execute(f"SELECT source_row_id FROM {parquet_sql([bundle['row_map']])} WHERE billing_npi='1234567893' AND service_month=? LIMIT 1",[bundle['assessment']['scope']['service_month']]).fetchone()[0]
    c=cmd(db,c,actor,'record_cluster_assessment',snapshot_id=snapshot,member_npi='1234567893',mechanism='Unresolved activity',benign_checks=['Role checked'],source_observation_ids=[row_id],fact_ids=[],disposition='unresolved',review_seconds=5)
    reviewer=actor|dict(sub='reviewer',roles=['reviewer']);key=Ed25519PrivateKey.generate()
    monkeypatch.setenv('FRAUD_BUSTER_REVIEW_PRIVATE_KEY',key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode())
    monkeypatch.setenv('FRAUD_BUSTER_REVIEW_PUBLIC_KEY',key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode())
    evaluation=chain[3];metrics=load_json(evaluation['payload']['metrics'][0]);token=attest_campaign_reviews(db,reviewer,evaluation)
    review_date=db.execute('SELECT max(occurred_at)::date FROM review_event WHERE case_id=%s',(c['case_id'],)).fetchone()[0]
    records=authenticated_reviews(token,'campaign',review_date.isoformat(),selection_hash=metrics['selection_hash'])
    from datetime import timedelta
    assert authenticated_reviews(token,'campaign',(review_date-timedelta(days=1)).isoformat(),selection_hash=metrics['selection_hash'])==[]
    assert len(records)==1 and records[0]['channel']=='baseline' and records[0]['disposition']=='unresolved'
    assert authenticated_reviews(token,'campaign',review_date.isoformat(),selection_hash='wrong')==[]
    with pytest.raises(Forbidden):attest_campaign_reviews(db,actor,evaluation)


def test_benign_review_must_cover_selected_month(db,investigation_chain):
    from fraud_buster.investigations.io import parquet_sql
    import duckdb
    snapshot,actor=cluster_setup(db,investigation_chain)
    c=create_cluster_case(db,actor,'old-evidence',dict(cluster_snapshot_id=snapshot,title='Scoped review'))
    c=cmd(db,c,actor,'triage');c=cmd(db,c,actor,'start_review')
    bundle=c['cluster_refs'][0]['bundle']
    with duckdb.connect() as reader:
        row_id=reader.execute(f"SELECT source_row_id FROM {parquet_sql([bundle['row_map']])} WHERE billing_npi='1234567893' AND service_month<>? LIMIT 1",[bundle['assessment']['scope']['service_month']]).fetchone()[0]
    with pytest.raises(ValueError,match='Source observation'):
        cmd(db,c,actor,'record_cluster_assessment',snapshot_id=snapshot,member_npi='1234567893',mechanism='No concern identified',benign_checks=['Checked period'],source_observation_ids=[row_id],fact_ids=[],disposition='benign',review_seconds=5)
