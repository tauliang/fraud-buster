"""Dagster asset graph backed by the same verified campaign checkpoints as the CLI."""
import json
from pathlib import Path
from dagster import Definitions,AssetOut,AssetKey,Output,Failure,multi_asset,resource,mem_io_manager,in_process_executor
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.investigations.campaign import run_investigation
from fraud_buster.investigations.io import load_json

STAGES=['qualified','references','features','scores','similarity','communities','assessments','evaluation','packages','campaign']
DEPENDENCIES=dict(qualified=[],references=[],features=['qualified','references'],scores=['features'],similarity=['scores','features'],
                  communities=['features','scores','references'],assessments=['communities','similarity','features','references'],
                  evaluation=['features','scores','assessments','references'],packages=['assessments','evaluation'],campaign=STAGES[:-1])


def run_key(config):return canonical_id('investigation_run_key',config)


@resource(config_schema={'config_file':str})
def investigation_settings(context):
    envelope=json.loads(Path(context.resource_config['config_file']).read_text())
    if set(envelope) not in ({'config','settings'},{'config','settings','reviews'}):raise ValueError('Expected investigation config and settings')
    return envelope


@multi_asset(outs={s:AssetOut(key=AssetKey('investigation_'+s)) for s in STAGES},
             internal_asset_deps={s:{AssetKey('investigation_'+d) for d in DEPENDENCIES[s]} for s in STAGES},required_resource_keys={'investigation'})
def investigation_assets(context):
    envelope=context.resources.investigation;result=run_investigation(envelope['config'],envelope['settings'],reviews=envelope.get('reviews'))
    if result['state']!='complete':raise Failure(description='Investigation '+result['state']+': '+','.join(result['reasons']))
    for artifact in result['payload']['stage_manifests']:
        value=load_json(artifact);yield Output(value,output_name=value['stage'],metadata={'manifest_id':value['manifest_id'],'run_key':run_key(envelope['config'])})
    yield Output(result,output_name='campaign',metadata={'manifest_id':result['manifest_id']})


defs=Definitions(assets=[investigation_assets],resources={'investigation':investigation_settings,'io_manager':mem_io_manager},executor=in_process_executor)
