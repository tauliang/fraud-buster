"""Full-file replacement, reference invalidation and verified reuse contracts."""
from copy import deepcopy
import hashlib
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.storage.artifacts import commit_artifact
from fiscal_sentry.pipelines.invalidation import plan_backfill


def fixture(root,changed=False,reverse=False):
    root.mkdir();path=root/'source.parquet'
    rows=[{'month':f'2020-{i:02d}','npi':'fictional','lines':i+(10 if changed and i==2 else 0)} for i in range(1,13)]
    if reverse:rows.reverse()
    pq.write_table(pa.Table.from_pylist(rows),path,row_group_size=3)
    artifact=commit_artifact(path,root,hashlib.sha256(path.read_bytes()).hexdigest())
    return {'contract_version':1,'snapshot_id':'a'*64,'dataset_id':'fictional-hcpcs','revision_id':canonical_id('dataset_revision',{'dataset_id':'fictional-hcpcs','artifact_hash':artifact['sha256']}),
      'artifact':artifact,'scope':{'dataset':'hcpcs','provider_role':'billing','program':'Medicaid','cohort':'fictional'},
      'month_column':'month','logical_columns':['month','npi','lines'],'adapter_hash':'b'*64,'policy_hashes':['c'*64],
      'reference_ids':['d'*64],'config_hashes':['e'*64],'transform_commit':'f'*40,'dependency_lock_hash':'1'*64,
      'runtime_version':'3.12.14','candidate_ids':['2'*64],'max_rows':10000}


def graph():
    return {'contract_version':1,'assets':[
      {'asset_id':'month-02','kind':'monthly','months':['2020-02'],'uses_references':False,'depends_on':[]},
      {'asset_id':'month-12','kind':'monthly','months':['2020-12'],'uses_references':False,'depends_on':[]},
      {'asset_id':'window-09','kind':'rolling','months':[f'2020-{i:02d}' for i in range(1,10)],'uses_references':False,'depends_on':['month-02']},
      {'asset_id':'window-10','kind':'rolling','months':[f'2020-{i:02d}' for i in range(2,11)],'uses_references':False,'depends_on':[]},
      {'asset_id':'temporal','kind':'temporal','months':['2020-02'],'uses_references':True,'depends_on':[]},
      {'asset_id':'trained-model','kind':'model','months':['2020-02'],'uses_references':False,'depends_on':[]},
      {'asset_id':'evidence','kind':'evidence','months':[],'uses_references':False,'depends_on':['temporal','window-09']}], 'cached_outputs':{}}


def test_historical_month_and_reference_changes_invalidate_dependents(tmp_path):
    old=fixture(tmp_path/'old');new=fixture(tmp_path/'new',True)
    result=plan_backfill(old,new,graph())
    assert result['affected_partitions']==['2020-02']
    assert {'window-09','window-10'}<=set(result['growth_windows'])
    assert 'trained-model' in result['models_to_reevaluate']
    assert 'evidence' in result['rebuild_assets'] and 'month-12' not in result['invalidated_assets']
    refs=deepcopy(old);refs['reference_ids']=['9'*64]
    reference=plan_backfill(old,refs,graph())
    assert reference['affected_partitions']==[]
    assert set(reference['invalidated_assets'])=={'temporal','evidence'}
    assert result['publication']=='private' and result['retained_snapshot_id']==old['snapshot_id']


def test_invalid_or_missing_input(tmp_path):
    old=fixture(tmp_path/'old')
    for field,value in [('revision_id','9'*64),('logical_columns',['month']),('max_rows',1),('month_column','absent')]:
        bad=deepcopy(old);bad[field]=value
        with pytest.raises(ValueError):plan_backfill(old,bad,graph())
    missing=deepcopy(old);missing.pop('reference_ids')
    with pytest.raises(ValueError):plan_backfill(old,missing,graph())
    cyclic=graph();cyclic['assets'][0]['depends_on']=['window-09']
    with pytest.raises(ValueError):plan_backfill(old,old,cyclic)
    path=Path(old['artifact']['uri'].removeprefix('file://'));path.chmod(0o644);path.write_bytes(b'corrupt')
    with pytest.raises(ValueError):plan_backfill(old,old,graph())


def test_scope_and_provenance(tmp_path):
    old=fixture(tmp_path/'old');new=fixture(tmp_path/'new',True)
    result=plan_backfill(old,new,graph())
    assert result['scope']==old['scope']
    assert result['old_revision_id']==old['revision_id'] and result['new_revision_id']==new['revision_id']
    assert result['scanned_rows']=={'old':12,'new':12}
    changed=deepcopy(new);changed['scope']['provider_role']='prescribing'
    with pytest.raises(ValueError):plan_backfill(old,changed,graph())


def test_verified_reuse_and_candidate_difference(tmp_path):
    old=fixture(tmp_path/'old');new=fixture(tmp_path/'new',reverse=True)
    deps=graph();preview=plan_backfill(old,new,deps)
    assert preview['affected_partitions']==[]
    deps['cached_outputs']['month-12']={'fingerprint':preview['asset_fingerprints']['month-12'],'artifact':old['artifact']}
    result=plan_backfill(old,new,deps)
    assert result['reuse_assets']==['month-12']
    assert result==plan_backfill(old,new,deps)
    deps['cached_outputs']['month-12']['fingerprint']='8'*64
    assert 'month-12' in plan_backfill(old,new,deps)['rebuild_assets']
    new['candidate_ids']=['3'*64]
    difference=plan_backfill(old,new,graph())['candidate_difference']
    assert difference=={'added':['3'*64],'removed':['2'*64],'unchanged':[]}


@pytest.mark.parametrize('field,value',[('adapter_hash','6'*64),('policy_hashes',['6'*64]),('config_hashes',['6'*64]),('transform_commit','6'*40),('dependency_lock_hash','6'*64),('runtime_version','3.12.15')])
def test_semantic_changes_invalidate_all_assets(tmp_path,field,value):
    old=fixture(tmp_path/'old');new=deepcopy(old);new[field]=value
    result=plan_backfill(old,new,graph())
    assert set(result['rebuild_assets'])=={a['asset_id'] for a in graph()['assets']}


def test_missing_month_is_removed_not_zero_filled(tmp_path):
    old=fixture(tmp_path/'old');new=fixture(tmp_path/'new')
    path=tmp_path/'new'/'replacement.parquet'
    table=pq.read_table(Path(new['artifact']['uri'].removeprefix('file://')))
    pq.write_table(pa.Table.from_pylist([row for row in table.to_pylist() if row['month']!='2020-02']),path)
    new['artifact']=commit_artifact(path,tmp_path/'new',hashlib.sha256(path.read_bytes()).hexdigest())
    new['revision_id']=canonical_id('dataset_revision',{'dataset_id':new['dataset_id'],'artifact_hash':new['artifact']['sha256']})
    result=plan_backfill(old,new,graph())
    assert result['affected_partitions']==['2020-02']
    assert '2020-02' not in result['logical_summaries']['new']
    assert {'window-09','window-10'}<=set(result['growth_windows'])


def test_link_fingerprints_bind_source_and_configuration_inputs():
    from fiscal_sentry.pipelines.invalidation import plan_link_invalidation
    before={'contract_version':1,'assets':[{'asset_id':'counts','kind':'monthly','months':['2024-01'],'uses_references':False,'depends_on':[]}],
            'cached_outputs':{},'base_fingerprints':{'counts':'a'*64}}
    first=plan_link_invalidation('0'*64,'1'*64,before)
    after=deepcopy(before);after['base_fingerprints']['counts']='b'*64
    second=plan_link_invalidation('0'*64,'1'*64,after)
    assert second['asset_fingerprints']['counts']!=first['asset_fingerprints']['counts']
