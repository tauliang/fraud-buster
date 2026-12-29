from copy import deepcopy
from pathlib import Path
import pytest


def inputs(tmp_path):
    settings={key:str(tmp_path/key) for key in ('raw_root','build_root','artifact_root')}
    for value in settings.values():Path(value).mkdir()
    config={'version':1,'as_of':'2026-10-20','transform_commit':'a'*40,'dependency_lock_hash':'b'*64,
            'sources':[{'key':'hcpcs','filename':'source.parquet','sha256':'c'*64,'bytes':1,'rows':1}],
            'references':[{'kind':'family','filename':'family.json','sha256':'d'*64,'known_at':'2017-01-01'}]}
    return config,settings


def test_protocol_rejects_unknown_fields_and_unsafe_paths(tmp_path):
    from fraud_buster.investigations.protocol import freeze_protocol
    cfg,settings=inputs(tmp_path)
    with pytest.raises(ValueError):freeze_protocol(cfg|{'invented':True},settings)
    with pytest.raises(ValueError):freeze_protocol(cfg,settings|{'artifact_root':settings['raw_root']})
    link=tmp_path/'link';link.symlink_to(settings['raw_root'])
    with pytest.raises(ValueError):freeze_protocol(cfg,settings|{'raw_root':str(link)})
    with pytest.raises(ValueError):freeze_protocol(cfg,settings|{'raw_root':str(tmp_path)})


def test_policy_change_changes_protocol_id(tmp_path):
    from fraud_buster.investigations.protocol import freeze_protocol,public_summary
    from fraud_buster.investigations.contracts import validate_manifest
    cfg,settings=inputs(tmp_path)
    result=freeze_protocol(cfg,settings)
    assert result==freeze_protocol(cfg,settings)
    assert result['manifest_id']!=freeze_protocol(cfg|{'seed':78},settings)['manifest_id']
    assert result['manifest_id']!=freeze_protocol(cfg|{'as_of':'2026-10-21'},settings)['manifest_id']
    assert str(tmp_path) not in str(public_summary(result))
    changed=deepcopy(result);changed['coverage']['input_rows']=4
    with pytest.raises(ValueError):validate_manifest(changed)


@pytest.mark.parametrize('patch',[{'seed':-1},{'max_training_rows':0},{'feature_limit':25},{'sources':[]},{'references':[]}])
def test_invalid_partition_or_model_budget_is_rejected(tmp_path,patch):
    from fraud_buster.investigations.protocol import freeze_protocol
    cfg,settings=inputs(tmp_path)
    with pytest.raises(ValueError):freeze_protocol(cfg|patch,settings)


def test_closed_stage_payloads_and_incomplete_coverage_are_rejected(tmp_path):
    from fraud_buster.investigations.protocol import freeze_protocol
    from fraud_buster.investigations.contracts import validate_manifest,make_manifest
    cfg,settings=inputs(tmp_path);protocol=freeze_protocol(cfg,settings)
    with pytest.raises(ValueError):make_manifest('qualified',protocol,{}, {'input_rows':2,'selected_rows':1})
    with pytest.raises(ValueError):make_manifest('similarity',protocol,{'anything':[]})
    blocked=make_manifest('scores',protocol,None,state='blocked',reasons=['missing_reference'])
    assert validate_manifest(blocked)['payload'] is None
