"""Durable local execution receipts; no ready snapshot or channel publication."""
import json
import subprocess

from dagster import ResourceDefinition, materialize, mem_io_manager
from fiscal_sentry.contracts.errors import CapabilityBlocked, IntegrityFailure, StaleVersion
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.contracts.manifests import validate_manifest
from fiscal_sentry.features.contracts import CountInput, RunContext
from fiscal_sentry.pipelines.definitions import qualified_count_input, hcpcs_monthly
from fiscal_sentry.runtime.build_context import claim_build, write_receipt
from fiscal_sentry.storage.artifacts import verify_artifact

_OPERATIONAL=(CapabilityBlocked,IntegrityFailure,ValueError,OSError,subprocess.TimeoutExpired)


def _verified_receipt(value,run):
    payload=dict(value)
    identity=payload.pop('receipt_id',None)
    if identity!=canonical_id('build_receipt',payload) or value['fingerprint']!=run.fingerprint or value['run_id']!=run.run_id or value['attempt']!=run.attempt:
        raise IntegrityFailure('Stored execution receipt identity is invalid')
    if value['state']!='complete' or not value['features_built'] or not value['assets']:
        return False
    for asset in value['assets']:
        validate_manifest(asset)
        for output in asset['outputs']:
            manifest={k:output[k] for k in ('contract_version','root','uri','sha256','bytes','state')}
            if not verify_artifact(manifest):
                raise IntegrityFailure('Completed build evidence is unavailable')
    return True


def build_assets(resolved_inputs: dict[str,object],context: dict[str,object]) -> dict[str,object]:
    data=CountInput.model_validate(resolved_inputs).model_dump()
    run=RunContext.model_validate(context)
    input_hash=canonical_id('build_inputs',data)
    with claim_build(run.model_dump(),input_hash=input_hash) as owner:
        result={'contract_version':1,'run_id':run.run_id,'attempt':run.attempt,'fingerprint':run.fingerprint,
            'build_root':str(owner.root),'state':'building','features_built':False,'assets':[],
            'stage':'qualification','error_code':None}
        receipt=owner.root/'execution.json'
        try:
            if not verify_artifact(data['facts']):
                raise IntegrityFailure('Pinned source facts are unavailable')
            if receipt.exists():
                cached=json.loads(receipt.read_text())
                if _verified_receipt(cached,run):
                    return cached
            bundle={'inputs':data,'context':run.model_dump() | {'build_root':str(owner.root),'owned_attempt':True}}
            execution=materialize([qualified_count_input,hcpcs_monthly],
                resources={'bundle':ResourceDefinition.hardcoded_resource(bundle),'io_manager':mem_io_manager},raise_on_error=True)
            if not execution.success:
                raise IntegrityFailure('Dagster execution did not complete')
            asset=validate_manifest(execution.output_for_node('hcpcs_monthly'))
            owner.assert_current()
            result.update(state='complete',features_built=True,assets=[asset],stage='complete')
        except _OPERATIONAL as exc:
            result.update(state='blocked' if isinstance(exc,CapabilityBlocked) else 'failed',
                error_code=getattr(exc,'code','build_failure'),stage='failed')
        owner.assert_current()
        result['receipt_id']=canonical_id('build_receipt',result)
        write_receipt(owner,result)
        return result
