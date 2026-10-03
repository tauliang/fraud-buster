"""Trusted pipeline publication and authorized immutable context reads."""
from datetime import date
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fiscal_sentry.api.catalog import CatalogReads,public,NotFound
from fiscal_sentry.api.auth import Principal
from fiscal_sentry.contracts.errors import IntegrityFailure,Forbidden
from fiscal_sentry.references.exhibits import build_exhibit,verify_exhibit


def publish_status_context(connection,snapshot_id,subject,month,sources,policy,rule,artifact_root):
    """Pipeline-only: reviewed config is never supplied through an HTTP write."""
    scopes=[{k:v for k,v in subject.items() if k in {'dataset','program','cohort'}}|{'provider_role':subject['role']}]
    actor=Principal(sub='status-pipeline',roles=['administrator'],data_scopes=scopes)
    catalog=CatalogReads(connection)
    snapshot=catalog.snapshot(snapshot_id,actor)
    scope=snapshot['context']['count_input']['ledger']['scope']
    expected={k:v for k,v in subject.items() if k in {'dataset','program','cohort','revision_ids'}}|{'provider_role':subject['role']}
    if expected!=scope:raise ValueError('Activity subject scope differs from pinned snapshot')
    # Pin activity existence without joining any reference rows into monthly facts.
    start=date.fromisoformat(month+'-01')
    history=catalog.history(snapshot_id,actor,subject['npi'],subject['role'],subject['dataset'],start,start)
    if history['items'][0]['status']!='available':raise ValueError('Pinned activity month is missing or suppressed')
    for source in sources:
        row=catalog.one('SELECT provenance FROM dataset_revision WHERE revision_id=%s AND integrity_state=\'verified\'',(source['revision_id'],))['provenance']
        adapter=source['adapter'];artifact=source['artifact'];metadata=source['metadata']
        if (row['artifact_hash']!=artifact['sha256'] or row['dataset_id']!=adapter['dataset_id'] or row['observed_bytes']!=artifact['bytes']
            or row['scope'].get('cohort')!=subject['cohort'] or row['scope'].get('program')!=adapter['program'] or row['scope'].get('role')!='provider'
            or row['source_dates']!= {k:v for k,v in metadata.items() if k in {'observed','release','extract'}}):
            raise ValueError('Reference provenance differs from registered revision')
    envelope=build_exhibit(snapshot_id,subject,month,sources,policy,rule,artifact_root)
    payload=verify_exhibit(envelope)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('''INSERT INTO status_context(exhibit_id,snapshot_id,subject_npi,month,reference_scopes,envelope)
            VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
            (envelope['exhibit_id'],snapshot_id,subject['npi'],month,Jsonb(payload['reference_scopes']),Jsonb(envelope)))
        cursor.execute('SELECT envelope FROM status_context WHERE exhibit_id=%s',(envelope['exhibit_id'],))
        if cursor.fetchone()['envelope']!=envelope:raise IntegrityFailure('Status exhibit identity conflicts')
    return envelope


def read_status_context(catalog,identity,actor):
    row=catalog.one('SELECT snapshot_id,subject_npi,month,reference_scopes,envelope FROM status_context WHERE exhibit_id=%s',(identity,))
    snapshot=catalog.snapshot(row['snapshot_id'],actor)
    for scope in row['reference_scopes']:actor.require_scope(scope)
    payload=verify_exhibit(row['envelope'])
    if (payload['snapshot_id']!=row['snapshot_id'] or payload['reference_scopes']!=row['reference_scopes']
        or payload['subject']['npi']!=row['subject_npi'] or payload['month']!=row['month']
        or payload['match']['scope']!=snapshot['context']['count_input']['ledger']['scope']):
        raise IntegrityFailure('Status context catalog scope differs from immutable evidence')
    start=date.fromisoformat(payload['month']+'-01')
    activity=catalog.history(row['snapshot_id'],actor,payload['subject']['npi'],payload['subject']['role'],payload['subject']['dataset'],start,start)
    if activity['items'][0]['status']!='available':raise IntegrityFailure('Pinned activity month is unavailable')
    # Full evidence retained in artifact; API preview is bounded and explicitly marked.
    total=len(payload['match']['exhibits']);preview=payload['match']['exhibits'][:100]
    candidate=payload['evaluation']['candidate']
    evaluation=payload['evaluation']|{'candidate':None if candidate is None else {k:v for k,v in candidate.items() if k not in {'exhibits','matching_locators'}}}
    return public({'exhibit_id':identity,'snapshot_id':row['snapshot_id'],'subject':payload['subject'],'month':payload['month'],
      'scope':payload['match']['scope'],'reference_scopes':payload['reference_scopes'],'evaluation':evaluation,
      'activity':{'released_lines':activity['items'][0]['released_lines'],'allocation_status':'unallocated_across_reference_dates'},
      'exhibits':preview,'total_reference_rows':total,'truncated':total>len(preview),
      'case_attachment_status':payload['case_attachment_status'],'policy_hash':payload['match']['policy_hash']})


def list_status_context(catalog,snapshot_id,actor,subject=None,after=None,limit=50):
    catalog.snapshot(snapshot_id,actor)
    if not 1<=limit<=100:raise ValueError('Status context limit must be between 1 and 100')
    with catalog.connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('''SELECT exhibit_id,reference_scopes FROM status_context WHERE snapshot_id=%s
            AND (%s::text IS NULL OR subject_npi=%s) AND (%s::text IS NULL OR exhibit_id>%s)
            ORDER BY exhibit_id LIMIT %s''',(snapshot_id,subject,subject,after,after,limit+1))
        rows=cursor.fetchall()
    items=[];restricted=False
    for row in rows[:limit]:
        try:
            for scope in row['reference_scopes']:actor.require_scope(scope)
        except Forbidden:restricted=True;continue
        items.append(read_status_context(catalog,row['exhibit_id'],actor))
    return {'items':items,'qualification_status':'restricted' if restricted else 'available' if items else 'unavailable',
            'next_after':rows[limit-1]['exhibit_id'] if len(rows)>limit else None}
