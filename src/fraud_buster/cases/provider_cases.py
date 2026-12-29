"""Verified operator intake and existing case-event origins for provider windows."""
from pathlib import Path
from uuid import uuid4
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel,ConfigDict,Field
from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import CatalogReads
from fraud_buster.cases.service import review_role,authorize,event
from fraud_buster.contracts.errors import Forbidden,IntegrityFailure,IdempotencyConflict
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.evidence.provider import verify_provider_dossier

class ProviderCase(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    dossier_id:str=Field(pattern=r'^[0-9a-f]{64}$')
    title:str=Field(min_length=1,max_length=256)
    unassigned:bool=False


def _authorize_bundle(actor, bundle, settings):
    """Operator-only API: roots come from trusted deployment configuration.

    No HTTP registration endpoint exists. Retained original sources must remain
    available under provider_source_roots (or trusted operator read mounts).
    """
    person=principal(actor);review_role(person);person.require_action('read')
    for scope in bundle['required_scopes']:person.require_scope(scope)
    allowed=str(Path(settings['artifact_root']))
    if any(a['root']!=allowed for a in (bundle['manifest_artifact'],bundle['row_map'])):raise Forbidden('Dossier artifacts are outside configured storage')
    roots={str(Path(p)) for p in settings.get('provider_source_roots',[])}
    if bundle['source']['root'] not in roots:raise Forbidden('Original source is outside configured read roots')
    return person


def register_provider_dossier(connection,actor,bundle,settings):
    """Register a fully verified operator dossier under the trusted storage roots."""
    person = _authorize_bundle(actor, bundle, settings)
    # Mounted physical storage is checked by artifact/source verification; the
    # logical identity and original source digest remain frozen in the bundle.
    if not verify_provider_dossier(bundle):raise IntegrityFailure('Provider dossier failed original source verification')
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('INSERT INTO provider_dossier(dossier_id,bundle_id,actor,payload) VALUES(%s,%s,%s,%s) ON CONFLICT(dossier_id) DO NOTHING RETURNING dossier_id',
            (bundle['dossier_id'],bundle['bundle_id'],person.sub,Jsonb(bundle)))
        inserted=cursor.fetchone() is not None
        cursor.execute('SELECT payload FROM provider_dossier WHERE dossier_id=%s',(bundle['dossier_id'],));prior=cursor.fetchone()['payload']
        if prior!=bundle:raise IntegrityFailure('Registered dossier identity conflicts')
    return dict(dossier_id=bundle['dossier_id'],bundle_id=bundle['bundle_id'],status='registered' if inserted else 'already_registered')


def pin_provider(connection,identity,person):
    if len(identity)!=64 or any(c not in '0123456789abcdef' for c in identity):raise ValueError('Invalid provider dossier')
    bundle=CatalogReads(connection).one('SELECT payload FROM provider_dossier WHERE dossier_id=%s',(identity,))['payload']
    person.require_action('read')
    for scope in bundle['required_scopes']:person.require_scope(scope)
    if not verify_provider_dossier(bundle,full=False):raise IntegrityFailure('Pinned provider dossier is unavailable')
    return {k:bundle[k] for k in ('dossier_id','bundle_id','subject','window','scope','required_scopes')}|dict(bundle=bundle)


def insert_provider(cursor,case_id,item,actor):
    cursor.execute('INSERT INTO case_provider_pin(case_id,dossier_id,actor,pinned) VALUES(%s,%s,%s,%s)',(case_id,item['dossier_id'],actor,Jsonb(item)))


def create_provider_case(connection,actor,key,body):
    person=principal(actor);review_role(person);normalized=ProviderCase.model_validate(body).model_dump()
    if not isinstance(key,str) or not 1<=len(key)<=128 or key.strip()!=key or not normalized['title'].strip():raise ValueError('Invalid provider case creation')
    if not normalized['unassigned']:
        normalized.pop('unassigned')
    digest=canonical_id('provider_case_creation',normalized)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        lock=canonical_id('case_key',dict(principal=person.sub,key=key));cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(lock[:15],16),))
        cursor.execute('SELECT original_response,body_hash,payload FROM review_case WHERE principal_id=%s AND idempotency_key=%s',(person.sub,key));prior=cursor.fetchone()
        if prior:
            authorize(person,prior['payload'])
            if prior['body_hash']!=digest:raise IdempotencyConflict('Creation key was already used')
            return prior['original_response']
        item=pin_provider(connection,normalized['dossier_id'],person)
        from fraud_buster.deep_dive.source import is_episode, existing_case
        if is_episode(item['bundle']):
            current = existing_case(connection, person, item['bundle'])
            if current is not None:
                return current
        case=dict(contract_version=1,case_id=str(uuid4()),version=1,state='open',disposition=None,assignee='' if normalized.get('unassigned') else person.sub,title=normalized['title'],signals=[],provider_refs_version=1,provider_refs=[item],notes=[],readiness=None,approval_basis_hash=None,last_event_sequence=1)
        cursor.execute("INSERT INTO review_case(case_id,principal_id,idempotency_key,body_hash,original_response,state,assignee,version,payload) VALUES(%s,%s,%s,%s,%s,'open',%s,1,%s)",(case['case_id'],person.sub,key,digest,Jsonb(case),case['assignee'],Jsonb(case)))
        insert_provider(cursor,case['case_id'],item,person.sub)
        result=event(cursor,case,person.sub,dict(command_id='creation',type='create',reason='Standalone provider case created unreviewed',evidence_refs=[item['bundle_id']],parameters=normalized),0)
        cursor.execute('UPDATE review_case SET original_response=%s WHERE case_id=%s',(Jsonb(result),case['case_id']))
        return result


def verify_provider_refs(case):
    return all(verify_provider_dossier(item['bundle']) for item in case.get('provider_refs',[]))


def register_growth_exhibits(connection, actor, dossier_id, settings):
    """Rebuild a v1 observation as a separate v2 dossier. Never rewrite a case."""
    import pyarrow.parquet as pq
    from fraud_buster.evidence.provider import build_provider_dossier, _LOCATORS
    from fraud_buster.storage.mounts import artifact_path

    original = pin_provider(connection, dossier_id, principal(actor))['bundle']
    _authorize_bundle(actor, original, settings)
    if original['contract_version'] != 1 or original['origin'] != 'standalone_provider':
        raise ValueError('A legacy standalone provider dossier is required')
    if not verify_provider_dossier(original):
        raise IntegrityFailure('Original provider dossier is unavailable')
    with pq.ParquetFile(artifact_path(original['row_map'])) as data:
        locators = data.read(columns=list(_LOCATORS)).to_pylist()
    calc = original['calculation']
    counts = {month: count for phase in ('baseline', 'scoring')
              for month, count in zip(calc[phase+'_months'], calc[phase+'_counts'], strict=True)
              if count is not None}
    fields = ('source','subject','scope','rule','hypothesis','coverage','limitations')
    enriched = build_provider_dossier(
        **{key: original[key] for key in fields}, locators=locators,
        end_month=original['window']['end_month'], monthly_counts=counts,
        artifact_root=settings['artifact_root'], include_exhibits=True)
    return register_provider_dossier(connection, actor, enriched, settings)
