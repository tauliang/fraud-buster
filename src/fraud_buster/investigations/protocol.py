"""Freeze operator policy without reading or changing source observations."""
from fraud_buster.investigations.contracts import InvestigationConfig, Settings, make_manifest, validate_manifest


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
    from fraud_buster.investigations.io import config,require_inputs,store_json
    from fraud_buster.investigations.curation import _verified
    require_inputs(original_protocol,population)
    if population['stage']!='qualified':raise ValueError('Only qualified source partitions can be reused')
    old,new=config(original_protocol),config(new_protocol)
    keys=('sources','buckets','max_partition_rows','dependency_lock_hash')
    if any(old[k]!=new[k] for k in keys):raise ValueError('Source or curation policy changed')
    for file in ('curation.py','partitions.py','io.py','contracts.py'):
        path='src/fraud_buster/investigations/'+file
        prior=subprocess.check_output(['git','show',old['transform_commit']+':'+path],stderr=subprocess.DEVNULL)
        if prior!=Path(path).read_bytes():raise ValueError('Source transform changed; rebuild required')
    _verified(new,settings)
    provenance=store_json({'protocol':original_protocol,'population':population},settings)
    return make_manifest('qualified',new_protocol,population['payload'],population['coverage'],
                         inputs=[new_protocol['manifest_id'],population['manifest_id']],
                         artifacts=population['artifacts']+[provenance])


def adopt_features(features,qualified,references,original_protocol,new_protocol,settings,*,current_qualified,current_references):
    """Reuse exact feature producers/inputs after unrelated implementation changes.

    Observation IDs retain their original population identity, resolved by the
    immutable ancestry record. This never re-labels a changed reference/source.
    """
    import subprocess
    from pathlib import Path
    from fraud_buster.investigations.io import config,require_inputs,store_json
    from fraud_buster.investigations.curation import _verified
    require_inputs(original_protocol,features,qualified,references)
    require_inputs(new_protocol,current_qualified,current_references)
    if not {qualified['manifest_id'],references['manifest_id']}<=set(features['input_ids']):
        raise ValueError('Original feature predecessors differ')
    if current_qualified['payload']!=qualified['payload'] or current_references['payload']!=references['payload']:
        raise ValueError('Qualified feature predecessors differ')
    old,new=config(original_protocol),config(new_protocol)
    if {k:v for k,v in old.items() if k!='transform_commit'}!={k:v for k,v in new.items() if k!='transform_commit'}:
        raise ValueError('Feature inputs or policies changed; rebuild required')
    for name in ('contracts.py','io.py','curation.py','partitions.py','features.py','edges.py','hypotheses.py',
                 'references.py','benchmarks.py','entity_groups.py'):
        path='src/fraud_buster/investigations/'+name
        try:
            previous = subprocess.check_output(['git','show',old['transform_commit']+':'+path],stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError as exc:
            raise ValueError('Feature producer changed; rebuild required') from exc
        if previous != Path(path).read_bytes():
            raise ValueError('Feature producer changed; rebuild required')
    _verified(new,settings)
    ancestry=store_json(dict(original_protocol=original_protocol,features=features,qualified=qualified,references=references),settings)
    return make_manifest('features',new_protocol,features['payload'],features['coverage'],
        inputs=[new_protocol['manifest_id'],features['manifest_id'],current_qualified['manifest_id'],current_references['manifest_id']],artifacts=features['artifacts']+[ancestry],reasons=features['reasons'])
