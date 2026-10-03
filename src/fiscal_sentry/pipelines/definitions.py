"""Dagster's foundation -> independently qualified count feature graph."""
import json
from pathlib import Path

from dagster import Definitions, asset, mem_io_manager, resource, in_process_executor
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.features.contracts import CountInput, RunContext
from fiscal_sentry.runtime.build_context import claim_build

from fiscal_sentry.features.monthly import build_count_features, validate_count_inputs


@asset(required_resource_keys={'bundle'})
def qualified_count_input(context):
    bundle=context.resources.bundle
    data,run,_=validate_count_inputs(bundle['inputs'],bundle['context'])
    return {'inputs':data,'context':run.model_dump()}


@asset
def hcpcs_monthly(qualified_count_input):
    return build_count_features(qualified_count_input['inputs'],qualified_count_input['context'])


@resource(config_schema={'input_manifest':str})
def configured_bundle(context):
    envelope=json.loads(Path(context.resource_config['input_manifest']).read_text())
    if not isinstance(envelope,dict) or set(envelope)!={'inputs','context'}:
        raise ValueError('Manifest requires exactly inputs and context')
    data=CountInput.model_validate(envelope['inputs']).model_dump()
    run=RunContext.model_validate(envelope['context'])
    with claim_build(run.model_dump(),input_hash=canonical_id('build_inputs',data)) as owner:
        yield {'inputs':data,'context':run.model_dump() | {'build_root':str(owner.root),'owned_attempt':True}}


defs=Definitions(assets=[qualified_count_input,hcpcs_monthly],
    resources={'io_manager':mem_io_manager,'bundle':configured_bundle},executor=in_process_executor)
