from pathlib import Path
import importlib
import pytest
from fiscal_sentry.cases.service import create_case
from fiscal_sentry.contracts.errors import IntegrityFailure


def settings(tmp_path):
    result={key:tmp_path/key for key in ('raw_root','build_root','artifact_root')}
    for root in result.values():root.mkdir()
    return result|{'seed_demo':True,'external_raw':False,'scenario_file':Path('config/demo/scenarios.json')}


def test_published_demo_is_real_idempotent_and_keeps_cases(db,tmp_path):
    module=importlib.import_module('fiscal_sentry.operations.demo_seed');cfg=settings(tmp_path)
    result=module.seed_local_demo(db,cfg)
    assert result['activation']=='fixture'
    assert db.execute('SELECT count(*) FROM signal').fetchone()[0]>=1
    who={'sub':'demo-analyst','roles':['analyst'],'data_scopes':[{'dataset':'hcpcs','program':'Medicaid','provider_role':'billing','cohort':'fictional'}]}
    signal=db.execute('SELECT signal_id FROM signal LIMIT 1').fetchone()[0]
    case=create_case(db,who,'seed-restart-case',{'signal_ids':[signal]})
    assert module.seed_local_demo(db,cfg)==result
    assert db.execute('SELECT count(*) FROM review_case').fetchone()[0]==1
    assert db.execute('SELECT count(*) FROM status_context').fetchone()[0]==1
    assert db.execute('SELECT count(*) FROM relationship_snapshot').fetchone()[0]==1
    proposal=db.execute('SELECT payload FROM link_proposal').fetchone()[0]
    assert proposal['observations'][1]['npi_raw'] is None
    assert module.verify_local_receipt(db,cfg)==result
    assert case['case_id']


def test_missing_or_changed_seed_evidence_fails_closed(db,tmp_path):
    module=importlib.import_module('fiscal_sentry.operations.demo_seed');cfg=settings(tmp_path)
    result=module.seed_local_demo(db,cfg)
    artifact=Path(result['artifacts'][0]['root'])/'objects'/'sha256'/result['artifacts'][0]['sha256'][:2]/result['artifacts'][0]['sha256']
    artifact.chmod(0o644);artifact.write_bytes(b'corrupt')
    with pytest.raises(IntegrityFailure):module.seed_local_demo(db,cfg)
    with pytest.raises(IntegrityFailure):module.verify_local_receipt(db,cfg)


def test_changed_seed_version_requires_explicit_upgrade(db,tmp_path):
    module=importlib.import_module('fiscal_sentry.operations.demo_seed');cfg=settings(tmp_path)
    module.seed_local_demo(db,cfg)
    changed=tmp_path/'scenario.json';changed.write_text('{"version":"changed"}')
    with pytest.raises(ValueError,match='version|changed'):module.seed_local_demo(db,cfg|{'scenario_file':changed})


def test_external_root_is_never_seeded(db,tmp_path):
    module=importlib.import_module('fiscal_sentry.operations.demo_seed');cfg=settings(tmp_path)
    with pytest.raises(ValueError):module.seed_local_demo(db,cfg|{'external_raw':True})
    result=module.seed_local_demo(db,cfg|{'external_raw':True,'seed_demo':False})
    assert result['state']=='unseeded'
    assert not list(cfg['raw_root'].iterdir())
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0


def test_local_readiness_reports_corrupt_seed_as_unavailable(db,tmp_path):
    from cryptography.hazmat.primitives.asymmetric import rsa
    from fastapi.testclient import TestClient
    from fiscal_sentry.operations.local import make_local_app
    from fiscal_sentry.api.catalog import CatalogReads
    from contextlib import contextmanager
    module=importlib.import_module('fiscal_sentry.operations.demo_seed');cfg=settings(tmp_path)
    result=module.seed_local_demo(db,cfg)
    @contextmanager
    def connection():yield db
    app=make_local_app(cfg|{'local_demo':True,'auth_mode':'oidc','bind':'0.0.0.0','oidc_issuer':'https://local.example.test','oidc_audience':'local','oidc_jwks_url':'https://local.example.test/keys'},b'x'*32,
        {'catalog':CatalogReads(db),'connection':db},private_key=rsa.generate_private_key(public_exponent=65537,key_size=2048))
    client=TestClient(app,base_url="http://127.0.0.1")
    assert client.get('/health/live').status_code==200
    assert client.get('/health/ready').status_code==200
    artifact=Path(result['artifacts'][0]['root'])/'objects'/'sha256'/result['artifacts'][0]['sha256'][:2]/result['artifacts'][0]['sha256']
    artifact.unlink()
    assert client.get('/health/ready').status_code==503


def test_seed_contains_distinct_count_releases_for_pinned_evidence_demo(db,tmp_path):
    module=importlib.import_module('fiscal_sentry.operations.demo_seed');cfg=settings(tmp_path)
    receipt=module.seed_local_demo(db,cfg)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==2
    assert receipt['counts']['snapshot_id']!=receipt['historical']['snapshot_id']


def test_interrupted_seed_rolls_back_catalog_and_resumes(db,tmp_path,monkeypatch):
    module=importlib.import_module('fiscal_sentry.operations.demo_seed');cfg=settings(tmp_path)
    original=module._status
    def unavailable(*args):raise OSError('reference storage unavailable')
    monkeypatch.setattr(module,'_status',unavailable)
    with pytest.raises(OSError):module.seed_local_demo(db,cfg)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM local_receipt').fetchone()[0]==0
    monkeypatch.setattr(module,'_status',original)
    result=module.seed_local_demo(db,cfg)
    assert result['state']=='seeded' and db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==2
