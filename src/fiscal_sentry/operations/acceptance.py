"""Semantic publication identity shared by every pilot acceptance receipt."""
from fiscal_sentry.catalog.publication import PublicationManifest
from fiscal_sentry.contracts.identity import canonical_id,canonical_json
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.storage.artifacts import verify_artifact

BUDGET_FIELDS=('memory_mb','spill_mb','threads','timeout_seconds','require_full_sources')


def closed_publication(publication,sources):
    data=PublicationManifest.model_validate(publication).model_dump()
    payload={k:v for k,v in data.items() if k not in ('manifest_hash','manifest_artifact')}
    artifact=data['manifest_artifact']
    if data['manifest_hash']!=canonical_id('publication_manifest',payload) or artifact['bytes']>100*1024**2 or not verify_artifact(artifact) or artifact_path(artifact).read_bytes()!=canonical_json(payload):raise IntegrityFailure('Publication completion is unavailable or changed')
    hashes={s['sha256'] for s in sources}
    if not {s['artifact']['sha256'] for s in data['context']['sources']}<=hashes:raise IntegrityFailure('Publication source hashes differ from qualification')
    return data


def acceptance_basis(publication,sources,settings):
    data=closed_publication(publication,sources)
    context=data['context'];run=context['batch_context']['feature_context'];rule=context['batch_context']['rule']
    semantic={key:run[key] for key in ('revision_ids','reference_ids','transform_commit','policy_hashes','config_hashes','dependency_lock_hash','runtime_version','input_ids')}
    return canonical_id('pilot_acceptance_basis',{'sources':sources,'snapshot_id':data['snapshot_id'],'publication_manifest_hash':data['manifest_hash'],
        'semantic_inputs':semantic,'rule_hash':rule['rule_hash'],'rule_config_hash':rule['config_hash'],
        'scope':context['count_input']['ledger']['scope'],'budgets':{k:settings[k] for k in BUDGET_FIELDS}})
