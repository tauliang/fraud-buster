from pathlib import Path
import hashlib
import importlib
import json
import pyarrow as pa
import pyarrow.parquet as pq
import pytest


def source(tmp_path):
    rows=[]
    for npi,counts in [('1234567893',[20]*6+[120]*3),('1000000004',[20]*9)]:
        for month,lines in enumerate(counts,1):
            rows.append({'BILLING_PROVIDER_NPI_NUM':npi,'SERVICING_PROVIDER_NPI_NUM':None,
                         'HCPCS_CODE':'A0001','CLAIM_FROM_MONTH':f'2018-{month:02}',
                         'TOTAL_PATIENTS':11,'TOTAL_CLAIM_LINES':lines,'TOTAL_PAID':float('nan')})
    raw=tmp_path/'raw';raw.mkdir();path=raw/'counts.parquet';table=pa.Table.from_pylist(rows);table=table.set_column(1,'SERVICING_PROVIDER_NPI_NUM',pa.array([None]*len(rows),type=pa.string()));pq.write_table(table,path)
    cfg={key:tmp_path/key for key in ('build_root','artifact_root')}
    for root in cfg.values():root.mkdir()
    item={'key':'hcpcs','name':path.name,'release':'2026-02-09','size':path.stat().st_size,
          'checksum':'sha256:'+hashlib.sha256(path.read_bytes()).hexdigest(),'rows':len(rows),
          'title':'Real-source test input','url':'https://stopendataprod.blob.core.windows.net/datasets/test.parquet'}
    manifest=tmp_path/'sources.json';manifest.write_text(json.dumps({'datasets':[item]}))
    policy={'version':'real-hhs-v1','end_month':'2018-09','screen_pairs':32,'seed_row_group':0,
            'lead_pairs':1,'control_pairs':1,'max_rows':1000}
    profile=tmp_path/'profile.json';profile.write_text(json.dumps(policy))
    return cfg|{'raw_root':raw,'real_demo':True,'seed_demo':False,'external_raw':True,
                'real_manifest':manifest,'real_profile':profile,'build_commit':'a'*40,
                'demo_cohort':'hhs-demo-2018-09'},rows


def test_real_demo_replays_original_cells_and_is_idempotent(db,tmp_path):
    module=importlib.import_module('fraud_buster.operations.real_demo');cfg,rows=source(tmp_path)
    receipt=module.seed_real_demo(db,cfg)
    assert receipt['state']=='real_data' and receipt['activation']=='real_public_data'
    assert receipt['report']['cohort_rows']==len(rows)
    assert receipt['report']['signals']>=1
    assert receipt['report']['screening']['control_pairs']==1
    assert receipt['report']['population_claim']=='selected_cohort_only'
    assert module.seed_real_demo(db,cfg)==receipt
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==1
    from fraud_buster.features.monthly import artifact_path
    projection=pq.read_table(artifact_path(receipt['projection'])).to_pylist()
    assert len(projection)==len(rows)
    assert projection[0]['TOTAL_PAID']!=projection[0]['TOTAL_PAID']
    for projected,origin in zip(projection,receipt['report']['origin_rows']):
        assert all((projected[k]!=projected[k] and rows[origin['physical_ordinal']][k]!=rows[origin['physical_ordinal']][k]) or projected[k]==rows[origin['physical_ordinal']][k] for k in projected)
    assert receipt['report']['monetary_claims_allowed'] is False
    from fraud_buster.api.catalog import load_json
    from fraud_buster.evidence.verify import recompute
    bundle=db.execute('SELECT payload FROM evidence_bundle LIMIT 1').fetchone()[0]
    source_file=next(item for item in bundle['files'] if item['path']=='inputs/source-manifests.json')
    reference=load_json(source_file['artifact'])[0]
    assert reference['projection_origin']['sha256']==receipt['origin_manifest']['sha256']
    assert reference['projection_origin'] in bundle['retention_dependencies']
    assert recompute(bundle)['rows']>0


def test_changed_parent_fails_before_publication(db,tmp_path):
    module=importlib.import_module('fraud_buster.operations.real_demo');cfg,_=source(tmp_path)
    path=cfg['raw_root']/'counts.parquet';path.write_bytes(b'changed')
    with pytest.raises((ValueError,OSError)):module.seed_real_demo(db,cfg)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM local_receipt').fetchone()[0]==0


def test_missing_raw_files_and_oversized_cohort_fail_closed(db,tmp_path):
    module=importlib.import_module('fraud_buster.operations.real_demo');cfg,_=source(tmp_path)
    profile=json.loads(cfg['real_profile'].read_text());profile['max_rows']=1;cfg['real_profile'].write_text(json.dumps(profile))
    with pytest.raises(ValueError,match='budget'):module.seed_real_demo(db,cfg)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0
    (cfg['raw_root']/'counts.parquet').unlink()
    with pytest.raises(OSError):module.seed_real_demo(db,cfg)


def test_receipt_and_profile_changes_are_detected(db,tmp_path):
    from fraud_buster.operations.real_demo import seed_real_demo,profile
    from fraud_buster.operations.demo_seed import verify_local_receipt
    cfg,_=source(tmp_path)
    receipt=seed_real_demo(db,cfg)
    artifact=Path(receipt['report_artifact']['uri'].removeprefix('file://'))
    original=artifact.read_bytes();artifact.chmod(0o600);artifact.write_bytes(b'broken')
    with pytest.raises(Exception):verify_local_receipt(db,cfg)
    artifact.write_bytes(original)
    raw=cfg['raw_root']/'counts.parquet';raw.touch()
    with pytest.raises(ValueError,match='changed'):verify_local_receipt(db,cfg)
    value=json.loads(cfg['real_profile'].read_text());value['screen_pairs']=0;cfg['real_profile'].write_text(json.dumps(value))
    with pytest.raises(ValueError,match='budget'):profile(cfg)


def test_real_configuration_does_not_publish_without_leads(db,tmp_path):
    from fraud_buster.operations.real_demo import seed_real_demo
    cfg,_=source(tmp_path)
    with pytest.raises(ValueError,match='explicit'):seed_real_demo(db,cfg|{'seed_demo':True})
    with pytest.raises(ValueError,match='pinned'):seed_real_demo(db,cfg|{'build_commit':'uncommitted'})
    policy=json.loads(cfg['real_profile'].read_text());policy['end_month']='2024-12';cfg['real_profile'].write_text(json.dumps(policy))
    with pytest.raises(ValueError,match='No R001'):seed_real_demo(db,cfg)
    assert db.execute('SELECT count(*) FROM snapshot').fetchone()[0]==0


def test_real_report_is_visible_in_app_without_host_paths(db,tmp_path):
    from fraud_buster.operations.real_demo import seed_real_demo
    from fraud_buster.operations.local import make_local_app
    from fraud_buster.api.catalog import CatalogReads
    from fastapi.testclient import TestClient
    from cryptography.hazmat.primitives.asymmetric import rsa
    cfg,_=source(tmp_path);receipt=seed_real_demo(db,cfg)
    settings=cfg|{'local_demo':True,'auth_mode':'oidc','bind':'0.0.0.0','oidc_issuer':'https://local.example.test','oidc_audience':'local','oidc_jwks_url':'https://local.example.test/keys'}
    client=TestClient(make_local_app(settings,b'x'*32,{'catalog':CatalogReads(db),'connection':db},private_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)),base_url='http://127.0.0.1')
    response=client.get('/v1/demo/config')
    assert response.json()['starting_points']=={'snapshot_id':receipt['counts']['snapshot_id'],'proposal_id':None}
    public=response.json()['real_data']
    saved=receipt['report']
    assert public['signals'] == saved['signals'] > 0
    assert public['screening'] == {key:saved['screening'][key] for key in
        ('pairs_screened','screened_rows','lead_pairs','control_pairs','period_start','period_end')}
    assert public['sources'] == [{key:source[key] for key in ('title','release','rows','sha256')}
                                 for source in saved['sources']]
    assert saved['screening']['selected_pairs'] and saved['origin_rows']
    for pair in saved['screening']['selected_pairs']:
        assert pair['billing_npi'] not in response.text
    assert 'selected_pairs' not in response.text and 'origin_rows' not in response.text
    assert 'counts.parquet' not in response.text and 'publisher_source_row_id' not in response.text
    assert str(tmp_path) not in response.text and 'file:' not in response.text
    assert client.get('/health/ready').json()['fictional'] is False


def test_origin_coordinates_cross_publisher_row_groups(tmp_path):
    from fraud_buster.operations.real_demo import _screen,profile,verified_sources
    from fraud_buster.detection.registry import resolve_rule
    cfg,_=source(tmp_path);path=cfg['raw_root']/'counts.parquet'
    table=pq.read_table(path);pq.write_table(table,path,row_group_size=12)
    manifest=json.loads(cfg['real_manifest'].read_text());item=manifest['datasets'][0]
    item.update(size=path.stat().st_size,checksum='sha256:'+hashlib.sha256(path.read_bytes()).hexdigest())
    cfg['real_manifest'].write_text(json.dumps(manifest))
    _,origins,_=_screen(cfg,profile(cfg),verified_sources(cfg)[0],cfg['build_root'],resolve_rule('R001',{'implementation_commit':'a'*40}))
    assert len(origins)==18 and {origin['row_group'] for origin in origins}=={0,1}
    for index,origin in enumerate(origins):
        assert origin['projection_physical_ordinal']==index
        assert (origin['row_group'],origin['row_in_group'])==divmod(origin['physical_ordinal'],12)
