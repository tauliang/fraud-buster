"""Cluster evidence origins use the existing immutable case-event workflow."""
from uuid import uuid4
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel,ConfigDict,Field
from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import CatalogReads
from fraud_buster.cases.service import review_role,event,authorize
from fraud_buster.contracts.errors import IdempotencyConflict,IntegrityFailure,Forbidden
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.investigations.evidence import verify_pinned_cluster


class ClusterCase(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    cluster_snapshot_id:str=Field(pattern=r'^[0-9a-f]{64}$')
    title:str=Field(min_length=1,max_length=256)


def pin_cluster(connection,snapshot,person):
    row=CatalogReads(connection).one('SELECT snapshot_id,cluster_id,payload FROM investigation_snapshot WHERE snapshot_id=%s',(snapshot,))
    bundle=row['payload'];person.require_action('read')
    for scope in bundle['required_scopes']:person.require_scope(scope)
    if not verify_pinned_cluster(bundle):raise IntegrityFailure('Pinned cluster evidence is unavailable')
    return dict(snapshot_id=snapshot,cluster_id=row['cluster_id'],bundle_id=bundle['bundle_id'],scope=bundle['scope'],required_scopes=bundle['required_scopes'],bundle=bundle)


def create_cluster_case(connection,actor,key,body):
    person=principal(actor);review_role(person);normalized=ClusterCase.model_validate(body).model_dump()
    if not isinstance(key,str) or not 1<=len(key)<=128 or key.strip()!=key or not normalized['title'].strip():raise ValueError('Invalid case creation')
    digest=canonical_id('cluster_case_creation',normalized)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        lock=canonical_id('case_key',dict(principal=person.sub,key=key));cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(lock[:15],16),))
        cursor.execute('SELECT original_response,body_hash,payload FROM review_case WHERE principal_id=%s AND idempotency_key=%s',(person.sub,key));prior=cursor.fetchone()
        if prior:
            authorize(person,prior['payload'])
            if prior['body_hash']!=digest:raise IdempotencyConflict('Creation key was already used')
            return prior['original_response']
        item=pin_cluster(connection,normalized['cluster_snapshot_id'],person)
        case=dict(contract_version=1,case_id=str(uuid4()),version=1,state='open',disposition=None,assignee=person.sub,title=normalized['title'],signals=[],
                  cluster_refs_version=1,cluster_refs=[item],notes=[],readiness=None,approval_basis_hash=None,last_event_sequence=1)
        cursor.execute("INSERT INTO review_case(case_id,principal_id,idempotency_key,body_hash,original_response,state,assignee,version,payload) VALUES(%s,%s,%s,%s,%s,'open',%s,1,%s)",
            (case['case_id'],person.sub,key,digest,Jsonb(case),person.sub,Jsonb(case)))
        cursor.execute('INSERT INTO case_cluster_pin(case_id,snapshot_id,actor,pinned) VALUES(%s,%s,%s,%s)',(case['case_id'],item['snapshot_id'],person.sub,Jsonb(item)))
        result=event(cursor,case,person.sub,dict(command_id='creation',type='create',reason='Cluster case created',evidence_refs=[item['bundle_id']],parameters=normalized),0)
        cursor.execute('UPDATE review_case SET original_response=%s WHERE case_id=%s',(Jsonb(result),case['case_id']))
        return result


def verify_cluster_refs(case):
    # Material review/export requires current bytes, beyond bounded interactive metadata checks.
    from fraud_buster.investigations.io import artifacts
    from fraud_buster.storage.artifacts import verify_artifact
    return all(verify_pinned_cluster(item['bundle']) and all(verify_artifact(a) for a in artifacts(item['bundle'])) for item in case.get('cluster_refs',[]))


def validate_review_source_scope(bundle,member,identities):
    import duckdb
    from fraud_buster.investigations.io import parquet_sql
    if not identities:raise ValueError('Source observation is required')
    with duckdb.connect(config={'threads':1,'memory_limit':'128MB','autoinstall_known_extensions':False,'autoload_known_extensions':False}) as db:
        rows=parquet_sql([bundle['row_map']])
        for identity in identities:
            if not db.execute(f'SELECT count(*) FROM {rows} WHERE source_row_id=? AND (billing_npi=? OR servicing_npi=?) AND service_month=?',[identity,member,member,bundle['assessment']['scope']['service_month']]).fetchone()[0]:raise ValueError('Source observation does not support this member and period')


def record_member_review(case,person,params):
    item=next((r for r in case.get('cluster_refs',[]) if r['snapshot_id']==params['snapshot_id']),None)
    if item is None:raise ValueError('Cluster is not pinned to this case')
    bundle=item['bundle'];member=params['member_npi']
    if member not in bundle['assessment']['members']:raise ValueError('Member is outside the pinned community')
    allowed=set(bundle['assessment']['member_fact_ids'].get(member,[]))
    if not set(params['fact_ids'])<=allowed:raise ValueError('Independent fact is not applicable to this member')
    if params['disposition']=='supported_concern' and (not params['fact_ids'] or not params['independent_corroboration']):raise ValueError('Supported concern needs applicable independent evidence')
    validate_review_source_scope(bundle,member,params['source_observation_ids'])
    case.setdefault('cluster_assessments',[]).append(params|dict(reviewer_id=person.sub,sequence=case['version']+1))


def attest_cluster_reviews(connection,case_id,actor,community_id):
    import os,time,jwt
    from fraud_buster.cases.service import get_case
    person=principal(actor)
    if 'reviewer' not in person.roles:raise Forbidden('Reviewer role is required')
    case=get_case(connection,case_id,actor)
    pins=[r for r in case.get('cluster_refs',[]) if r['cluster_id']==community_id]
    if not pins:raise ValueError('Community is not pinned to this case')
    key=os.environ.get('FRAUD_BUSTER_REVIEW_PRIVATE_KEY')
    if not key:raise ValueError('Review attestation issuer is not configured')
    records=[]
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT event_id,actor,body_hash,parameters,occurred_at,sequence FROM review_event WHERE case_id=%s AND type='record_cluster_assessment' ORDER BY sequence",(case_id,))
        for row in cursor.fetchall():
            if row['parameters']['snapshot_id'] not in {p['snapshot_id'] for p in pins}:continue
            records.append(row['parameters']|dict(reviewer_id=row['actor'],case_id=case_id,event_id=str(row['event_id']),event_hash=row['body_hash'],sequence=row['sequence'],reviewed_at=row['occurred_at'].date().isoformat()))
    now=int(time.time())
    return dict(token=jwt.encode(dict(iss='fraud-buster-review-events',aud='investigation-assessment',iat=now,exp=now+3600,community_id=community_id,reviews=records),key,algorithm='EdDSA'))


def attest_campaign_reviews(connection,actor,evaluation):
    """Bind authenticated case decisions to the frozen comparison workload."""
    import os,time,jwt
    from fraud_buster.investigations.contracts import validate_manifest
    from fraud_buster.investigations.io import load_json,artifacts
    from fraud_buster.storage.artifacts import verify_artifact
    from fraud_buster.cases.service import get_case
    person=principal(actor)
    if 'reviewer' not in person.roles:raise Forbidden('Reviewer role is required')
    evaluation=validate_manifest(evaluation)
    if evaluation['stage']!='evaluation' or evaluation['state']!='complete' or any(not verify_artifact(a) for a in artifacts(evaluation)):raise ValueError('Verified evaluation is required')
    metrics=load_json(evaluation['payload']['metrics'][0]);selection=metrics['selection'];scope={}
    for key,channel,stratum in (('top','model','top'),('baseline_top','baseline','top'),('borderline','model','borderline'),('controls','control','control')):
        for row in selection.get(key,[]):scope.setdefault((row['billing_npi'],row['family'],row['service_month']),[]).append((channel,stratum,row))
    key=os.environ.get('FRAUD_BUSTER_REVIEW_PRIVATE_KEY')
    if not key:raise ValueError('Review attestation issuer is not configured')
    records=[];allowed_cases={}
    members=sorted({k[0] for k in scope})
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT event_id,case_id,actor,body_hash,parameters,occurred_at,sequence FROM review_event WHERE type='record_cluster_assessment' AND parameters->>'member_npi'=ANY(%s) ORDER BY occurred_at,event_id",(members,))
        for row in cursor.fetchall():
            case_id=str(row['case_id'])
            if case_id not in allowed_cases:
                try:allowed_cases[case_id]=get_case(connection,case_id,actor)
                except Forbidden:allowed_cases[case_id]=None
            case=allowed_cases[case_id]
            if case is None:continue
            item=next((r for r in case.get('cluster_refs',[]) if r['snapshot_id']==row['parameters']['snapshot_id']),None)
            if item is None:continue
            bundle=item['bundle']
            if load_json(bundle['lineage'])['protocol']['config_hash']!=evaluation['config_hash']:continue
            cohort=bundle['assessment']['scope'];member=row['parameters']['member_npi']
            try:validate_review_source_scope(bundle,member,row['parameters'].get('source_observation_ids',[]))
            except ValueError:continue
            for channel,stratum,selected in scope.get((member,cohort['family'],cohort['service_month']),[]):
                records.append(row['parameters']|dict(case_id=case_id,event_id=str(row['event_id']),event_hash=row['body_hash'],reviewer_id=row['actor'],
                    reviewed_at=row['occurred_at'].date().isoformat(),sequence=len(records)+1,case_sequence=row['sequence'],channel=channel,stratum=stratum,identity_group=member,
                    selection_reason='model_only' if channel=='model' and not selected.get('deterministic_concern',False) else 'deterministic_concern',
                    inclusion_probability=selection.get('control_inclusion_probability') if stratum=='control' else 1.,identity_group_basis='billing_npi_related_groups_unqualified'))
    now=int(time.time())
    return dict(token=jwt.encode(dict(iss='fraud-buster-review-events',aud='investigation-assessment',iat=now,exp=now+3600,community_id='campaign',
        selection_hash=metrics['selection_hash'],reviews=records),key,algorithm='EdDSA'))
