import json
from pathlib import Path
from fraud_scout.investigations.campaign import run_investigation
from fraud_scout.investigations.io import load_json


def run(e,**kw):return run_investigation(e['protocol']['payload']['config'],e['settings'],**kw)


def test_no_credible_cluster_is_honest_goal_unmet(investigation_env):
    result=run(investigation_env)
    assert result['state']=='complete'
    findings=load_json(result['payload']['findings'][0])
    assert findings['identification_goal_achieved'] is False
    assert findings['credible_clusters']==0
    assert findings['population']['input_rows']==18
    assert findings['data_requests']


def test_resume_does_not_duplicate_clusters_or_cases(investigation_env):
    e=investigation_env;first=run(e);second=run(e,resume_run_id=first['manifest_id'])
    assert second['manifest_id']==first['manifest_id']
    assert first['payload']==second['payload']


def test_changed_reference_invalidates_descendant_models_and_clusters(investigation_env):
    e=investigation_env;first=run(e);e['protocol']=e['prepare'](seed=78);second=run(e)
    assert first['manifest_id']!=second['manifest_id']
    mismatch=run(e,resume_run_id=first['manifest_id'])
    assert mismatch['state']=='blocked'
    assert 'resume_protocol_mismatch' in mismatch['reasons']


def test_failed_partition_never_yields_clean_campaign(investigation_env):
    e=investigation_env;(Path(e['settings']['raw_root'])/'source.parquet').write_bytes(b'corrupt')
    result=run(e)
    assert result['state']=='failed'
    assert 'qualified_failed' in result['reasons']


def test_campaign_reports_requested_graph_and_score_coverage(investigation_env):
    e=investigation_env;e['protocol']=e['prepare'](max_graph_nodes=1)
    result=run(e)
    assert result['state']=='blocked'
    assert 'communities_blocked' in result['reasons']
    assert result['coverage']['metrics']['requested_nodes']==2


def test_campaign_cli_and_dagster_share_verified_stage_graph(investigation_env,monkeypatch,capsys):
    import sys
    from fraud_scout.cli import main
    from fraud_scout.pipelines.investigation_definitions import defs,run_key,STAGES
    from dagster import Definitions,materialize
    e=investigation_env;envelope=dict(config=e['protocol']['payload']['config'],settings=e['settings'])
    path=Path(e['settings']['build_root'])/'campaign-input.json';path.write_text(json.dumps(envelope))
    monkeypatch.setattr(sys,'argv',['fraud-scout','investigate','--config',str(path)])
    assert main()==0
    result=json.loads(capsys.readouterr().out);assert result['state']=='complete'
    Definitions.validate_loadable(defs)
    execution=defs.get_implicit_global_asset_job_def().execute_in_process(run_config={'resources':{'investigation':{'config':{'config_file':str(path)}}}})
    assert execution.success
    assert execution.output_for_node('investigation_assets','campaign')['manifest_id']==result['manifest_id']
    assert run_key(envelope['config'])==run_key(envelope['config']) and len(STAGES)==10


def test_active_build_and_corrupt_checkpoint_are_not_clean_success(investigation_env):
    import os,fcntl
    e=investigation_env;lock=os.open(Path(e['settings']['build_root'])/'investigation-campaign.lock',os.O_CREAT|os.O_RDWR,0o600)
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert 'another_campaign_is_active' in run(e)['reasons']
    finally:os.close(lock)
    result=run(e);from fraud_scout.storage.mounts import artifact_path
    path=artifact_path(result['payload']['findings'][0]);path.chmod(0o600);path.write_bytes(b'corrupt')
    assert run(e)['state']=='failed'


def test_immutable_review_inputs_reassess_without_refitting_unchanged_population(investigation_env):
    e=investigation_env;first=run(e)
    cfg=e['protocol']['payload']['config'];reviews=dict(communities={'unmatched':{'token':'invalid'}},evaluation=None)
    second=run_investigation(cfg,e['settings'],reviews=reviews)
    assert first['manifest_id']!=second['manifest_id']
    def stages(value):return {load_json(a)['stage']:load_json(a) for a in value['payload']['stage_manifests']}
    a,b=stages(first),stages(second)
    assert a['features']['manifest_id']==b['features']['manifest_id'] and a['scores']['manifest_id']==b['scores']['manifest_id']
    assert a['assessments']['manifest_id']!=b['assessments']['manifest_id']
    assert load_json(second['payload']['findings'][0])['identification_goal_achieved'] is False
    assert run_investigation(cfg,e['settings'],second['manifest_id'],reviews=reviews)['manifest_id']==second['manifest_id']


def test_complete_manifest_with_wrong_predecessors_is_not_reused(investigation_env):
    from fraud_scout.investigations.contracts import make_manifest
    from fraud_scout.investigations.campaign import checkpoint
    e=investigation_env;p=e['protocol'];run(e)
    root=Path(e['settings']['build_root']);(root/f"campaign-{p['manifest_id']}.json").unlink()
    path=root/f"features-{p['manifest_id']}.json";old=json.loads(path.read_bytes())
    forged=make_manifest('features',p,old['payload'],old['coverage'],inputs=[],artifacts=old['artifacts'])
    checkpoint(path,forged)
    assert run(e)['state']=='failed'
