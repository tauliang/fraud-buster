"""Reverified NDC relationship snapshots with first-publication provenance."""
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import hashlib
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fiscal_sentry.api.catalog import load_json,public
from fiscal_sentry.contracts.identity import canonical_id,canonical_json,input_fingerprint
from fiscal_sentry.contracts.errors import IntegrityFailure,Forbidden
from fiscal_sentry.contracts.manifests import validate_manifest
from fiscal_sentry.features.relationships import build_edges,validate_inputs,Input
from fiscal_sentry.storage.artifacts import ArtifactManifest,commit_artifact,verify_artifact


def semantic_manifest(manifest):
    return {key:value for key,value in manifest.items() if key not in {'run_id','manifest_id'}}


def verify_relationships(manifest):
    try:
        payload={key:value for key,value in manifest.items() if key!='manifest_id'}
        if manifest['manifest_id']!=canonical_id('relationship_manifest',payload):raise ValueError('Relationship manifest identity differs')
        validate_manifest(payload)
        if manifest['asset_name']!='ndc_relationships' or manifest['state']!='complete' or manifest['status']!='exploratory':raise ValueError('Relationship asset is not complete exploration')
        if input_fingerprint(manifest['semantic_context'])!=manifest['snapshot_id'] or manifest['asset_version']!=canonical_id('relationship_asset',{'fingerprint':manifest['snapshot_id']}):raise ValueError('Relationship snapshot identity differs')
        data=Input.model_validate(manifest['input_manifest'])
        context=manifest['semantic_context']|{'run_id':manifest['run_id'],'attempt':1,'fingerprint':manifest['snapshot_id'],'snapshot_id':manifest['snapshot_id'],
            'build_root':data.source.artifact.root,'artifact_root':data.source.artifact.root,'owner_token':str(uuid4()),
            'resource_limits':{'threads':4,'memory_mb':256,'spill_mb':256,'timeout_seconds':60}}
        validate_inputs(manifest['input_manifest'],context)
        if data.quality_policy.scope.model_dump()!=manifest['scope']:raise ValueError('Relationship source scope differs')
        if len(manifest['outputs'])!=2 or [o['schema_version'] for o in manifest['outputs']]!=['ndc-edges-v1','relationship-lineage-v1']:raise ValueError('Relationship outputs differ')
        for output in manifest['outputs']:
            artifact=ArtifactManifest.model_validate({k:output[k] for k in ArtifactManifest.model_fields}).model_dump()
            if artifact['bytes']>100*1024**2 or not verify_artifact(artifact):raise IntegrityFailure('Pinned relationship evidence is unavailable')
    except (ValueError,KeyError,TypeError):raise IntegrityFailure('Relationship manifest or input identity differs') from None
    return manifest


def publish_relationships(connection,manifest,context):
    """Trusted pipeline only; independently reproduce before ready registration."""
    manifest=verify_relationships(manifest)
    if build_edges(manifest['input_manifest'],context)!=manifest:raise IntegrityFailure('Relationship mart fails independent source replay')
    source=manifest['input_manifest']['source'];scope=manifest['scope']
    from fiscal_sentry.api.catalog import CatalogReads
    provenance=CatalogReads(connection).one("SELECT provenance FROM dataset_revision WHERE revision_id=%s AND integrity_state='verified'",(source['revision_id'],))['provenance']
    if (provenance['artifact_hash']!=source['artifact']['sha256'] or provenance['observed_bytes']!=source['artifact']['bytes']
        or provenance['dataset_id']!=source['adapter']['dataset_id'] or provenance['source_dates']!=source['source_dates']
        or provenance['scope']!={'program':scope['program'],'role':scope['provider_role'],'cohort':scope['cohort']}):raise IntegrityFailure('Registered NDC source provenance differs')
    data=canonical_json(manifest);identity=canonical_id('relationship_publication',semantic_manifest(manifest))
    root=Path(context['artifact_root'])
    with TemporaryDirectory(prefix='.relationship-publication-',dir=root) as folder:
        path=Path(folder)/'manifest.json';path.write_bytes(data)
        artifact=commit_artifact(path,root,hashlib.sha256(data).hexdigest())
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('''INSERT INTO relationship_snapshot(snapshot_id,revision_id,scope,manifest_artifact,semantic_hash,source_observed,reference_observed)
          VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
          (manifest['snapshot_id'],source['revision_id'],Jsonb(scope),Jsonb(artifact),identity,manifest['source_observed'],manifest['reference_observed']))
        cursor.execute('SELECT snapshot_id,scope,manifest_artifact,semantic_hash FROM relationship_snapshot WHERE snapshot_id=%s',(manifest['snapshot_id'],))
        row=cursor.fetchone()
        if row['semantic_hash']!=identity or row['scope']!=scope:raise IntegrityFailure('Relationship snapshot conflicts with first publication')
    return row


def require_roles(actor,scope):
    actor.require_action('read')
    for role in ('billing','prescribing'):
        actor.require_scope({key:scope[key] for key in ('dataset','program','cohort')}|{'provider_role':role})


def read_relationships(catalog,snapshot_id,actor):
    row=catalog.one('SELECT scope,revision_id,manifest_artifact,semantic_hash FROM relationship_snapshot WHERE snapshot_id=%s',(snapshot_id,))
    require_roles(actor,row['scope'])
    manifest=verify_relationships(load_json(row['manifest_artifact']))
    if (manifest['snapshot_id']!=snapshot_id or manifest['scope']!=row['scope'] or manifest['input_manifest']['source']['revision_id']!=row['revision_id']
        or canonical_id('relationship_publication',semantic_manifest(manifest))!=row['semantic_hash']):raise IntegrityFailure('Relationship catalog identity differs from pinned evidence')
    require_roles(actor,manifest['scope'])
    return manifest


def list_relationships(catalog,actor):
    actor.require_action('read')
    # Only operational metadata is loaded here; evidence is verified on selection.
    from psycopg.types.json import Jsonb
    authorized=[scope.model_dump() for scope in actor.data_scopes if scope.dataset=='ndc' and scope.provider_role=='billing']
    with catalog.connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('''SELECT snapshot_id,scope,source_observed,reference_observed FROM relationship_snapshot
          WHERE EXISTS(SELECT 1 FROM jsonb_array_elements(%s::jsonb) a WHERE scope @> a)
          ORDER BY snapshot_id LIMIT 100''',(Jsonb(authorized),))
        rows=cursor.fetchall()
    items=[]
    for row in rows:
        try:require_roles(actor,row['scope'])
        except Forbidden:continue
        items.append(public(row|{'status':'exploratory'}))
    return {'items':items,'qualification_status':'available' if items else 'unavailable'}
