"""Resolve the exact predecessor identities in an investigation's frozen lineage."""
from fraud_buster.investigations.contracts import make_manifest, validate_manifest
from fraud_buster.investigations.io import artifacts, config, load_json, require_inputs


STAGE_PARENTS = dict(qualified=('protocol',), references=('protocol',), features=('qualified', 'references'),
                     scores=('features',), similarity=('scores', 'features'),
                     communities=('features', 'scores', 'references'),
                     assessments=('communities', 'similarity', 'features', 'references'),
                     evaluation=('features', 'scores', 'assessments', 'references'),
                     packages=('assessments', 'evaluation', 'qualified', 'references', 'features',
                               'scores', 'similarity', 'communities'))


def _auxiliary_artifacts(manifest):
    outputs = {item['sha256'] for item in artifacts(manifest['payload'])}
    return {item['sha256']: item for item in manifest['artifacts'] if item['sha256'] not in outputs}


def _adopted_predecessors(manifest, by_stage, protocol, expected, actual):
    """Match the original manifest and policy in a producer's adoption record."""
    stage = manifest['stage']
    if stage == 'features':
        expected = expected | {protocol['manifest_id']}
    original_ids = actual - expected
    if len(original_ids) != 1 or not expected <= actual:
        return False
    original_id = next(iter(original_ids))
    for artifact in _auxiliary_artifacts(manifest).values():
        record = load_json(artifact)
        prior = record.get('population' if stage == 'qualified' else 'features', {})
        if prior.get('manifest_id') != original_id:
            continue
        old_protocol = record['protocol' if stage == 'qualified' else 'original_protocol']
        prior = validate_manifest(prior)
        if prior['stage'] != stage or prior['state'] != 'complete' or prior['payload'] != manifest['payload']:
            return False
        if prior['config_hash'] != old_protocol['config_hash']:
            return False
        old, new = config(old_protocol), config(protocol)
        keys = ('sources', 'buckets', 'max_partition_rows', 'dependency_lock_hash') if stage == 'qualified' else (
            key for key in new if key != 'transform_commit')
        if any(old[key] != new[key] for key in keys):
            return False
        if stage == 'features':
            for parent in ('qualified', 'references'):
                original_parent = validate_manifest(record[parent])
                if original_parent['manifest_id'] not in prior['input_ids'] or original_parent['payload'] != by_stage[parent]['payload']:
                    return False
        return True
    return False


def require_predecessors(manifest, by_stage, protocol):
    stage = manifest['stage']
    if any(manifest[key] != protocol[key] for key in ('config_hash', 'transform_commit', 'dependency_lock_hash', 'as_of')):
        raise ValueError('Lineage protocol identity differs')
    expected = {protocol['manifest_id'] if parent == 'protocol' else by_stage[parent]['manifest_id']
                for parent in STAGE_PARENTS[stage]}
    actual = set(manifest['input_ids'])
    if len(actual) != len(manifest['input_ids']):
        raise ValueError('Duplicate predecessor identity')
    if stage in ('assessments', 'evaluation'):
        review = _auxiliary_artifacts(manifest)
        if len(review) > 1:
            raise ValueError('Multiple review inputs in one stage')
        expected.update(review)
    if actual == expected:
        return
    if stage in ('qualified', 'features') and _adopted_predecessors(manifest, by_stage, protocol, expected, actual):
        return
    raise ValueError('Lineage predecessor identity differs')


def require_lineage(protocol, manifests):
    """Validate all retained dossier stages, including one stage per predecessor."""
    cfg = config(protocol)
    if protocol != make_manifest('protocol', cfg, {'config': cfg}):
        raise ValueError('Lineage protocol identity differs')
    by_stage = {manifest['stage']: manifest for manifest in manifests}
    if len(by_stage) != len(manifests) or set(by_stage) != STAGE_PARENTS.keys() - {'packages'}:
        raise ValueError('Incomplete or duplicate evidence lineage')
    require_inputs(protocol, *manifests)
    for manifest in manifests:
        require_predecessors(manifest, by_stage, protocol)
    return by_stage
