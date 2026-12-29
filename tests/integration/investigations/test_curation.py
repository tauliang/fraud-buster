from copy import deepcopy
from pathlib import Path
import pyarrow.parquet as pq
import pytest
from fraud_buster.storage.mounts import artifact_path


def test_cross_row_group_duplicates_are_quarantined(investigation_env):
    from fraud_buster.investigations.curation import qualify_population
    e=investigation_env;rows=deepcopy(e['rows']);rows.append(rows[0]);rows.append(rows[1]|{'BILLING_PROVIDER_NPI_NUM':None})
    result=qualify_population(e['prepare'](rows),e['settings'])
    assert result['state']=='complete',result
    assert result['coverage']['input_rows']==20
    assert result['coverage']['selected_rows']==17
    assert result['coverage']['primary_exclusions']=={'unresolved_duplicate_grain':2,'unusable_identity':1}
    typed=[row for a in result['payload']['typed_partitions'] for row in pq.read_table(artifact_path(a)).to_pylist()]
    assert sorted(r['physical_ordinal'] for r in typed)==list(range(20))
    assert {(r['row_group'],r['row_in_group']) for r in typed}=={divmod(i,7) for i in range(20)}
    assert all(r['TOTAL_PAID']!=r['TOTAL_PAID'] for r in typed)


def test_missing_partition_blocks_complete_population(investigation_env):
    from fraud_buster.investigations.curation import qualify_population
    e=investigation_env
    duplicate=[e['rows'][0]]*5
    result=qualify_population(e['prepare'](duplicate,max_partition_rows=2),e['settings'])
    assert result['state']=='failed' and result['payload'] is None
    assert result['coverage']['failed_partitions']>=1


def test_restart_reuses_only_verified_partitions(investigation_env):
    from fraud_buster.investigations.curation import qualify_population
    e=investigation_env;p=e['protocol'];s=e['settings']
    result=qualify_population(p,s)
    assert qualify_population(p,s)==result
    path=artifact_path(result['payload']['typed_partitions'][0]);path.chmod(0o600);path.write_bytes(b'corrupt')
    failed=qualify_population(p,s)
    assert failed['state']=='failed' and failed['payload'] is None


def test_changed_parent_source_fails_before_publication(investigation_env):
    from fraud_buster.investigations.curation import qualify_population
    e=investigation_env;(Path(e['settings']['raw_root'])/'source.parquet').write_bytes(b'bad')
    result=qualify_population(e['protocol'],e['settings'])
    assert result['state']=='failed'


def test_large_bucket_subdivides_without_splitting_duplicate_grains(investigation_env):
    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.contracts.identity import canonical_id
    from fraud_buster.quality.validation import validate_partition_ledger
    e=investigation_env;p=e['prepare'](buckets=1,max_partition_rows=4)
    result=qualify_population(p,e['settings'])
    assert result['state']=='complete',result
    assert len(result['payload']['typed_partitions'])>1
    assert validate_partition_ledger(result)['selected_rows']==18
    for artifact in result['payload']['typed_partitions']:
        table=pq.read_table(artifact_path(artifact))
        assert table.num_rows<=4
        for row in table.to_pylist():
            assert row['source_row_id']==canonical_id('source_row',{k:row[v] for k,v in [('revision_id','source_revision_id'),('row_group','row_group'),('row_in_group','row_in_group')]})


def test_reference_change_can_reuse_unchanged_curated_sources(investigation_env):
    import subprocess
    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.investigations.protocol import freeze_protocol,adopt_population
    e=investigation_env
    old=e['prepare'](transform_commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip())
    result=qualify_population(old,e['settings'])
    new=freeze_protocol(old['payload']['config']|{'as_of':'2026-10-21'},e['settings'])
    reused=adopt_population(result,old,new,e['settings'])
    assert reused['state']=='complete' and reused['config_hash']==new['config_hash']
    assert reused['payload']==result['payload']
    assert result['manifest_id'] in reused['input_ids']


def test_verified_feature_ancestry_can_be_reused_only_for_identical_producers(investigation_env):
    import subprocess
    from fraud_buster.investigations.protocol import adopt_features,freeze_protocol,adopt_population
    from fraud_buster.investigations.curation import qualify_population
    from fraud_buster.investigations.references import qualify_references
    from fraud_buster.investigations.features import build_investigation_features
    from fraud_buster.investigations.io import load_json
    e=investigation_env;head=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip();p=e['prepare'](transform_commit=head)
    q=qualify_population(p,e['settings']);r=qualify_references(p,e['settings']);f=build_investigation_features(q,r,p,e['settings'])
    cfg=p['payload']['config']|dict(transform_commit='b'*40);new=freeze_protocol(cfg,e['settings'])
    current=dict(current_qualified=adopt_population(q,p,new,e['settings']),current_references=qualify_references(new,e['settings']))
    result=adopt_features(f,q,r,p,new,e['settings'],**current)
    assert result['payload']==f['payload'] and result['config_hash']==new['config_hash']
    assert any(load_json(a).get('features',{}).get('manifest_id')==f['manifest_id'] for a in result['artifacts'] if a['sha256']==result['artifacts'][-1]['sha256'])
    with pytest.raises(ValueError):adopt_features(f,q,r,p,freeze_protocol(cfg|dict(seed=78),e['settings']),e['settings'],**current)

    forged=__import__('fraud_buster.investigations.contracts',fromlist=['make_manifest']).make_manifest('features',p,f['payload'],f['coverage'],artifacts=f['artifacts'])
    with pytest.raises(ValueError,match='Original feature predecessors'):
        adopt_features(forged,q,r,p,new,e['settings'],**current)


def test_feature_adoption_rejects_changed_payload_policy_or_producer(investigation_chain,monkeypatch):
    from fraud_buster.investigations.protocol import adopt_features,freeze_protocol
    from fraud_buster.investigations.contracts import make_manifest
    e,stages,_,_=investigation_chain;p=e['protocol'];q,r,f=stages[:3];s=e['settings']
    current=dict(current_qualified=q,current_references=r)
    changed=make_manifest('qualified',p,q['payload']|dict(row_sets=[]),q['coverage'],artifacts=q['artifacts'])
    with pytest.raises(ValueError,match='predecessors differ'):adopt_features(f,q,r,p,p,s,**(current|dict(current_qualified=changed)))
    new=freeze_protocol(p['payload']['config']|dict(seed=78),s)
    newq=make_manifest('qualified',new,q['payload'],q['coverage'],artifacts=q['artifacts'])
    newr=make_manifest('references',new,r['payload'],r['coverage'],artifacts=r['artifacts'])
    with pytest.raises(ValueError,match='policies changed'):adopt_features(f,q,r,p,new,s,current_qualified=newq,current_references=newr)
    monkeypatch.setattr('subprocess.check_output',lambda *a,**k:b'changed implementation')
    with pytest.raises(ValueError,match='producer changed'):adopt_features(f,q,r,p,p,s,**current)
