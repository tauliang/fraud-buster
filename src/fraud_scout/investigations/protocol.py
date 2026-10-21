"""Freeze operator policy without reading or changing source observations."""
from fraud_scout.investigations.contracts import InvestigationConfig, Settings, make_manifest, validate_manifest


def freeze_protocol(config,settings):
    Settings.model_validate(settings)
    cfg=InvestigationConfig.model_validate(config).model_dump(mode='json')
    return make_manifest('protocol',cfg,{'config':cfg})


def public_summary(manifest):
    value=validate_manifest(manifest)
    return {key:value[key] for key in ('stage','state','manifest_id','config_hash','as_of','coverage','reasons')}


def adopt_population(population,original_protocol,new_protocol,settings):
    """Reuse unchanged source transforms, retaining the original execution evidence."""
    import subprocess
    from pathlib import Path
    from fraud_scout.investigations.io import config,require_inputs,store_json
    from fraud_scout.investigations.curation import _verified
    require_inputs(original_protocol,population)
    if population['stage']!='qualified':raise ValueError('Only qualified source partitions can be reused')
    old,new=config(original_protocol),config(new_protocol)
    keys=('sources','buckets','max_partition_rows','dependency_lock_hash')
    if any(old[k]!=new[k] for k in keys):raise ValueError('Source or curation policy changed')
    for file in ('curation.py','partitions.py','io.py','contracts.py'):
        path='src/fraud_scout/investigations/'+file
        prior=subprocess.check_output(['git','show',old['transform_commit']+':'+path],stderr=subprocess.DEVNULL)
        if prior!=Path(path).read_bytes():raise ValueError('Source transform changed; rebuild required')
    _verified(new,settings)
    provenance=store_json({'protocol':original_protocol,'population':population},settings)
    return make_manifest('qualified',new_protocol,population['payload'],population['coverage'],
                         inputs=[new_protocol['manifest_id'],population['manifest_id']],
                         artifacts=population['artifacts']+[provenance])
