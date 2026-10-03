"""Acceptance pins historical state; retrieval authorizes and audits each download."""
from uuid import UUID, uuid4
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fiscal_sentry.api.auth import principal
from fiscal_sentry.api.catalog import CatalogReads, public
from fiscal_sentry.cases.service import authorize, get_case, review_role
from fiscal_sentry.contracts.errors import StaleVersion, IdempotencyConflict, IntegrityFailure
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.features.monthly import artifact_path
from fiscal_sentry.storage.artifacts import verify_artifact
from fiscal_sentry.evidence.verify import verify_bundle


def response(row):
    return {'contract_version':1,'job_id':str(row['job_id']),'case_id':str(row['case_id']),
        'case_version':row['pinned_version'],'last_event_sequence':row['last_event_sequence'],
        'state':row['state'],'artifact':public(row['artifact']),'error_code':row['error_code']}


def request_export(connection, case_id:str, actor:dict[str,object], expected_version:int)->dict[str,object]:
    if type(expected_version) is not int or expected_version<1: raise ValueError('Invalid case version')
    person=principal(actor);review_role(person)
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        case=get_case(connection,case_id,actor,lock=True)
        if case['version']!=expected_version: raise StaleVersion('Case version has changed')
        cursor.execute('SELECT * FROM export_job WHERE case_id=%s AND principal_id=%s AND pinned_version=%s',(case_id,person.sub,expected_version))
        existing=cursor.fetchone()
        if existing:
            return response(existing)|{'state':'queued','artifact':None,'error_code':None}
        # Read all events through the pinned sequence, not a paginated current read.
        cursor.execute('''SELECT event_id,sequence,actor,type,before_version,after_version,reason,evidence_refs,parameters,result,occurred_at
            FROM review_event WHERE case_id=%s AND sequence<=%s ORDER BY sequence''',(case_id,expected_version))
        events=[{k:str(v) if k=='event_id' else v.isoformat() if k=='occurred_at' else v for k,v in row.items()} for row in cursor.fetchall()]
        if len(events)!=expected_version or events[-1]['result']!=case:
            raise IntegrityFailure('Historical case events do not match current state')
        basis={'contract_version':1,'case_version':expected_version,'last_event_sequence':expected_version,'case':case,'events':events}
        identity=str(uuid4())
        cursor.execute('''INSERT INTO export_job(job_id,case_id,principal_id,pinned_version,last_event_sequence,basis_hash,basis,state)
            VALUES(%s,%s,%s,%s,%s,%s,%s,'queued') RETURNING *''',
            (identity,case_id,person.sub,expected_version,expected_version,canonical_id('case_export',basis),Jsonb(basis)))
        return response(cursor.fetchone())


def authorized_export(connection,identity,actor,lock=False):
    UUID(identity)
    row=CatalogReads(connection).one('SELECT * FROM export_job WHERE job_id=%s'+(' FOR UPDATE' if lock else ''),(identity,))
    authorize(principal(actor),row['basis']['case'])
    return row


def get_export(connection,job_id,actor):
    row=authorized_export(connection,job_id,actor)
    current=CatalogReads(connection).one('SELECT version FROM review_case WHERE case_id=%s',(row['case_id'],))
    return response(row)|{'current_case_version':current['version']}


def download_export(connection,job_id,actor):
    with connection.transaction():
        row=authorized_export(connection,job_id,actor)
        if row['state']!='complete': raise IdempotencyConflict('Export is not complete')
        if any(not verify_bundle(item['bundle']) for item in row['basis']['case']['signals']):
            raise IntegrityFailure('Pinned export evidence is unavailable')
        artifact=row['artifact']
        if artifact['bytes']>100*1024**2 or not verify_artifact(artifact): raise IntegrityFailure('Export artifact is unavailable')
        try: content=artifact_path(artifact).read_bytes()
        except OSError: raise IntegrityFailure('Export artifact is unavailable') from None
        # Authoritative audit records successful authenticated artifact retrieval.
        connection.execute('INSERT INTO export_download(download_id,job_id,actor) VALUES(%s,%s,%s)',(str(uuid4()),job_id,principal(actor).sub))
        return content
