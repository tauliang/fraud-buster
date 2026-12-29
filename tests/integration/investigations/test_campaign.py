import json
import os
import time
from pathlib import Path
from unittest.mock import patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fraud_buster.investigations import campaign
from fraud_buster.investigations.campaign import finish_campaign as original_finish
from fraud_buster.investigations.campaign import run_investigation
from fraud_buster.investigations.io import load_json


def run(e,**kw):return run_investigation(e['protocol']['payload']['config'],e['settings'],**kw)


@pytest.mark.parametrize('reviews', [
    {},
    {'communities': ['not a scope map']},
    {'communities': {'scope': {'unsigned': []}}},
    {'communities': {'scope': {'token': 'invalid'}}},
    {'evaluation': {'unsigned': []}},
    {'evaluation': {'token': 'invalid'}},
])
def test_untrusted_reviews_cannot_authorize_a_fresh_execution_allocation(investigation_env, reviews):
    e = investigation_env
    # Rejection must occur before reading any purported completed base.
    assert campaign._reviewed_base(Path(e['settings']['build_root']) / 'absent.json', e['protocol'], reviews) == {}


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
    from fraud_buster.cli import main
    from fraud_buster.pipelines.investigation_definitions import defs,run_key,STAGES
    from dagster import Definitions,materialize
    e=investigation_env;envelope=dict(config=e['protocol']['payload']['config'],settings=e['settings'])
    path=Path(e['settings']['build_root'])/'campaign-input.json';path.write_text(json.dumps(envelope))
    monkeypatch.setattr(sys,'argv',['fraud-buster','investigate','--config',str(path)])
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
    result=run(e);from fraud_buster.storage.mounts import artifact_path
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
    from fraud_buster.investigations.contracts import make_manifest
    from fraud_buster.investigations.campaign import checkpoint
    e=investigation_env;p=e['protocol'];run(e)
    root=Path(e['settings']['build_root']);(root/f"campaign-{p['manifest_id']}.json").unlink()
    path=root/f"features-{p['manifest_id']}.json";old=json.loads(path.read_bytes())
    forged=make_manifest('features',p,old['payload'],old['coverage'],inputs=[],artifacts=old['artifacts'])
    checkpoint(path,forged)
    assert run(e)['state']=='failed'


def fail_qualification(*_):
    raise ValueError('synthetic unavailable source')


def slow_communities(features, scores, references, protocol, settings):
    (Path(os.environ['FRAUD_BUSTER_TEST_MARKER_ROOT']) / 'graph-started').touch()
    time.sleep(30)
    raise AssertionError('graph computation exceeded its allocation')


def expire_during_finalization(stages, protocol, settings, **timing):
    result = original_finish(stages, protocol, settings, **timing)
    (Path(os.environ['FRAUD_BUSTER_TEST_MARKER_ROOT']) / 'finalization-finished').touch()
    return result


def test_expired_resume_does_no_stage_work(investigation_env, monkeypatch):
    e = investigation_env
    monkeypatch.setattr(campaign, 'qualify_population', fail_qualification)
    assert run(e)['state'] == 'failed'
    actual_clock = time.time_ns
    monkeypatch.setattr(time, 'time_ns', lambda: actual_clock() + 14_401 * 10**9)
    with patch.object(campaign, 'qualify_population') as qualification:
        result = run(e, resume_run_id=e['protocol']['manifest_id'])
    qualification.assert_not_called()
    assert result['state'] == 'blocked'
    assert 'execution_deadline_exceeded' in result['reasons']


def test_graph_worker_is_stopped_at_the_remaining_campaign_deadline(investigation_env, monkeypatch):
    e = investigation_env
    e['settings']['timeout_seconds'] = 14
    monkeypatch.setenv('FRAUD_BUSTER_TEST_MARKER_ROOT', e['settings']['build_root'])
    monkeypatch.setattr(campaign, 'discover_communities', slow_communities)
    started = time.monotonic()
    result = run(e)
    root = Path(e['settings']['build_root'])
    assert (root / 'graph-started').exists()
    assert time.monotonic() - started < 25
    assert result['state'] == 'blocked'
    assert {'communities_blocked', 'execution_deadline_exceeded'} <= set(result['reasons'])
    assert not list(root.glob('campaign-*.json'))


def wall_limited_community_worker(*args):
    from fraud_buster.investigations.communities import discover_communities

    root = Path(os.environ['FRAUD_BUSTER_TEST_MARKER_ROOT'])
    (root / 'wall-worker-started').touch()
    time.sleep(0.8)
    (root / 'wall-worker-finished').touch()
    return discover_communities(*args)


def wall_limited_scoring_worker(*args):
    from fraud_buster.investigations.model_runner import _score_worker

    root = Path(os.environ['FRAUD_BUSTER_TEST_MARKER_ROOT'])
    (root / 'wall-worker-started').touch()
    time.sleep(0.8)
    (root / 'wall-worker-finished').touch()
    return _score_worker(*args)


@pytest.mark.parametrize('stage', ['communities', 'scores'])
def test_frozen_wall_expiry_stops_active_campaign_worker(investigation_env, monkeypatch, stage):
    from types import SimpleNamespace
    from fraud_buster.investigations import execution, execution_budget, model_runner

    e = investigation_env
    root = Path(e['settings']['build_root'])
    marker = root / 'wall-worker-started'
    monkeypatch.setenv('FRAUD_BUSTER_TEST_MARKER_ROOT', str(root))
    if stage == 'communities':
        monkeypatch.setattr(campaign, 'discover_communities', wall_limited_community_worker)
    else:
        monkeypatch.setattr(model_runner, '_score_worker', wall_limited_scoring_worker)
    clock = SimpleNamespace(monotonic=time.monotonic,
                            time_ns=lambda: time.time_ns() + (14_401 * 10**9 if marker.exists() else 0))
    monkeypatch.setattr(execution, 'time', clock)
    monkeypatch.setattr(execution_budget, 'time', clock)
    wall_deadlines = []
    def trace(function, args, **kwargs):
        wall_deadlines.append(kwargs.get('wall_deadline_ns'))
        return execution.run_supervised(function, args, **kwargs)
    monkeypatch.setattr(campaign, 'run_supervised', trace)
    monkeypatch.setattr(model_runner, 'run_supervised', trace)

    result = run(e)

    assert marker.exists() and not (root / 'wall-worker-finished').exists()
    assert result['state'] == 'blocked'
    assert f'{stage}_blocked' in result['reasons']
    assert 'execution_deadline_exceeded' in result['reasons']
    assert not (root / f"{stage}-{e['protocol']['manifest_id']}.json").exists()
    assert not list(root.glob('campaign-*.json'))
    allocation = json.loads(next(root.glob('execution-allocation-*.json')).read_bytes())
    assert len(wall_deadlines) == list(campaign.PARENTS).index(stage) + 1
    assert set(wall_deadlines) == {allocation['deadline_wall_ns']}
    assert allocation['last_seen_wall_ns'] >= allocation['deadline_wall_ns']
    if stage == 'scores':
        report = json.loads(next(root.glob('scores-attempt-*.json')).read_bytes())
        assert report['state'] == 'blocked' and report['reasons'] == ['execution_deadline_exceeded']
    else:
        reports = [json.loads(p.read_bytes()) for p in root.glob('worker-attempt-*.json')]
        report = next(r for r in reports if r['function'] == 'wall_limited_community_worker')
        assert report['error_code'] == 'execution_deadline_exceeded'
    with monkeypatch.context() as rollback:
        rollback.setattr(execution, 'time', time)
        rollback.setattr(execution_budget, 'time', time)
        assert run(e)['reasons'] == ['qualified_blocked', 'execution_clock_regression']


def test_completed_cache_is_readable_but_recomputing_after_expiry_is_blocked(investigation_env, monkeypatch):
    e = investigation_env
    first = run(e)
    assert first['state'] == 'complete'
    actual_clock = time.time_ns
    monkeypatch.setattr(time, 'time_ns', lambda: actual_clock() + 14_401 * 10**9)
    assert run(e, resume_run_id=first['manifest_id']) == first
    path = Path(e['settings']['build_root']) / f"campaign-{e['protocol']['manifest_id']}.json"
    path.unlink()
    assert run(e)['state'] == 'blocked'
    assert not path.exists()


def test_ready_final_result_cannot_publish_after_deadline(investigation_env, monkeypatch):
    from types import SimpleNamespace
    from fraud_buster.investigations import execution, execution_budget

    e = investigation_env
    assert run(e)['state'] == 'complete'
    path = Path(e['settings']['build_root']) / f"campaign-{e['protocol']['manifest_id']}.json"
    path.unlink()
    marker = path.parent / 'finalization-finished'
    monkeypatch.setenv('FRAUD_BUSTER_TEST_MARKER_ROOT', e['settings']['build_root'])
    clock = SimpleNamespace(monotonic=time.monotonic,
                            time_ns=lambda: time.time_ns() + (14_401 * 10**9 if marker.exists() else 0))
    monkeypatch.setattr(execution, 'time', clock)
    monkeypatch.setattr(execution_budget, 'time', clock)
    monkeypatch.setattr(campaign, 'finish_campaign', expire_during_finalization)
    supervisor, deadlines = campaign.run_supervised, []
    def trace(function, args, **kwargs):
        deadlines.append(kwargs.get('wall_deadline_ns'))
        return supervisor(function, args, **kwargs)
    monkeypatch.setattr(campaign, 'run_supervised', trace)
    result = run(e)
    assert result['state'] == 'blocked'
    assert 'execution_deadline_exceeded' in result['reasons']
    assert not path.exists()
    allocation = json.loads(next(path.parent.glob('execution-allocation-*.json')).read_bytes())
    assert len(deadlines) == len(campaign.PARENTS) + 1
    assert set(deadlines) == {allocation['deadline_wall_ns']}


def test_only_review_bound_to_completed_base_can_receive_fresh_allocation(investigation_env, monkeypatch):
    e = investigation_env
    first = run(e)
    assert first['state'] == 'complete'
    stages = {stage['stage']: stage for stage in map(load_json, first['payload']['stage_manifests'])}
    cluster = load_json(stages['assessments']['payload']['clusters'][0])
    key = Ed25519PrivateKey.generate()
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    monkeypatch.setenv('FRAUD_BUSTER_REVIEW_PUBLIC_KEY', key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode())
    now = int(time.time())
    event = dict(reviewer_id='reviewer', event_id='event', case_id='case', event_hash='hash',
                 reviewed_at='2026-10-20', member_npi=cluster['members'][0], disposition='unresolved',
                 mechanism='reviewed mechanism', benign_checks=['checked'], source_observation_ids=['source'])
    token = jwt.encode(dict(iss='fraud-buster-review-events', aud='investigation-assessment',
                            exp=now + 3600, iat=now, community_id=cluster['community_id'], reviews=[event]),
                       key, algorithm='EdDSA')
    reviews = dict(communities={cluster['community_id']: {'token': token}}, evaluation=None)
    actual_clock = time.time_ns
    monkeypatch.setattr(time, 'time_ns', lambda: actual_clock() + 14_401 * 10**9)
    invalid = run(e, reviews=dict(communities={cluster['community_id']: {'token': 'invalid'}}))
    assert invalid['state'] == 'blocked'
    root = Path(e['settings']['build_root'])
    base_path = root / f"campaign-{e['protocol']['manifest_id']}.json"
    base_bytes = base_path.read_bytes()
    base_path.unlink()
    assert run(e, reviews=reviews)['state'] == 'blocked'
    base_path.write_bytes(base_bytes)
    for stage in ('qualified', 'references', 'features', 'scores', 'similarity', 'communities'):
        (root / f"{stage}-{e['protocol']['manifest_id']}.json").unlink()
    reviewed = run(e, reviews=reviews)
    assert reviewed['state'] == 'complete'
    retained = {stage['stage']: stage for stage in map(load_json, reviewed['payload']['stage_manifests'])}
    assert retained['scores']['manifest_id'] == stages['scores']['manifest_id']
    assert retained['assessments']['manifest_id'] != stages['assessments']['manifest_id']


def test_failed_stage_manifest_is_retained_for_operator_diagnosis(investigation_env,monkeypatch):
    import fraud_buster.investigations.campaign as campaign
    from fraud_buster.investigations.contracts import make_manifest
    e=investigation_env
    failed=make_manifest('qualified',e['protocol'],None,state='failed',reasons=['synthetic_source_failure'])
    monkeypatch.setattr(campaign,'_supervise',lambda *args,**kwargs:failed)
    result=run(e)
    assert result['state']=='failed'
    paths=list(Path(e['settings']['build_root']).glob('attempt-*.json'))
    assert len(paths)==1 and json.loads(paths[0].read_text())==failed


def test_supervision_stop_retains_actual_resource_metrics(tmp_path,monkeypatch):
    import fraud_buster.investigations.campaign as campaign
    from fraud_buster.investigations.execution import ExecutionLimit
    import pytest,time
    def exhausted(*args,**kwargs):
        kwargs['metrics']['peak_rss_bytes']=9*1024**3
        raise ExecutionLimit('execution_rss_exceeded')
    monkeypatch.setattr(campaign,'run_supervised',exhausted)
    with pytest.raises(ExecutionLimit):campaign._supervise(str,('test',),tmp_path,time.monotonic()+10)
    paths=list(tmp_path.glob('worker-attempt-*.json'))
    assert len(paths)==1
    report=json.loads(paths[0].read_text())
    assert report['metrics']['peak_rss_bytes']==9*1024**3 and report['error_code']=='execution_rss_exceeded'
