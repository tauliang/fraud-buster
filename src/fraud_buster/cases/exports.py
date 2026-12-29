"""Acceptance pins historical state; retrieval authorizes and audits each download."""
from fraud_buster.cases.records import verify_supplements
import hashlib
from uuid import UUID, uuid4
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import CatalogReads, public, NotFound
from fraud_buster.cases.service import authorize, get_case, review_role
from fraud_buster.contracts.errors import StaleVersion, IdempotencyConflict, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.features.monthly import artifact_path
from fraud_buster.storage.artifacts import verify_artifact
from fraud_buster.evidence.verify import verify_bundle
from fraud_buster.cases.cluster_cases import verify_cluster_refs
from fraud_buster.cases.provider_cases import verify_provider_refs
from fraud_buster.cases.limits import Capacity, MAX_EXPORT_BYTES, export_budget


def response(row):
    return {'contract_version':1,'job_id':str(row['job_id']),'case_id':str(row['case_id']),
        'case_version':row['pinned_version'],'last_event_sequence':row['last_event_sequence'],
        'state':row['state'],'artifact':public(row['artifact']),'error_code':row['error_code'],
        **({'summary_artifact':public(row['summary_artifact'])} if row.get('summary_artifact') else {})}


# Event deltas contain decisions once; cumulative projections stay in the audit DB.
_EVENT_DELTA="""jsonb_build_object('event_id',event_id,'sequence',sequence,'command_id',command_id,
    'actor',actor,'type',type,'before_version',before_version,'after_version',after_version,
    'reason',reason,'evidence_refs',evidence_refs,'parameters',parameters,
    'body_hash',body_hash,'occurred_at',occurred_at)"""


def request_export(connection, case_id:str, actor:dict[str,object], expected_version:int, *, budget_bytes=MAX_EXPORT_BYTES, settings=None)->dict[str,object]:
    if type(expected_version) is not int or expected_version<1:
        raise ValueError('Invalid case version')
    budget=export_budget(budget_bytes);UUID(case_id)
    person=principal(actor);review_role(person);person.require_action('read')
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        catalog=CatalogReads(connection)
        metadata=catalog.one("SELECT version,octet_length(payload::text) AS bytes,payload ? 'oig_refs' AS oig FROM review_case WHERE case_id=%s FOR UPDATE",(case_id,))
        if metadata['oig']:
            from fraud_buster.oig import adjudication
            adjudication.require_current(cursor,get_case(connection,case_id,actor),person,settings)
        # Authorize every current origin before version, retry or history checks.
        # The centralized projection includes malformed/empty-scope rejection.
        cursor.execute('SELECT case_worklist_scopes(payload) AS scopes FROM review_case WHERE case_id=%s',(case_id,))
        scopes=cursor.fetchone()['scopes']
        if not scopes:
            raise IntegrityFailure('Case has no pinned evidence scopes')
        for scope in scopes:person.require_scope(scope)
        from fraud_buster.automation.routing import check_access, policy
        if policy(settings):
            check_access(cursor,settings,get_case(connection,case_id,actor),person)
        from fraud_buster.cases.independent import independent_preflight,independent_review_view
        review_bytes=independent_preflight(connection,case_id,actor,budget_bytes=budget)
        if metadata['version']!=expected_version:
            raise StaleVersion('Case version has changed')
        cursor.execute('SELECT job_id,case_id,pinned_version,last_event_sequence,state,artifact,summary_artifact,error_code FROM export_job WHERE case_id=%s AND principal_id=%s AND pinned_version=%s',(case_id,person.sub,expected_version))
        existing=cursor.fetchone()
        if existing:
            return {k:v for k,v in response(existing).items() if k!='summary_artifact'}|{'state':'queued','artifact':None,'error_code':None}
        cursor.execute(f'SELECT COALESCE(sum(octet_length(({_EVENT_DELTA})::text)),0) AS bytes, count(*) AS count FROM review_event WHERE case_id=%s AND sequence<=%s',(case_id,expected_version))
        size=cursor.fetchone()
        if metadata['bytes']+size['bytes']+review_bytes+4096>budget:
            raise Capacity('Case history exceeds the export input budget')
        if size['count']!=expected_version:
            raise IntegrityFailure('Historical case event sequence is incomplete')
        matches=catalog.one('SELECT e.result=c.payload AS matches FROM review_event e JOIN review_case c USING(case_id) WHERE e.case_id=%s AND e.sequence=%s',(case_id,expected_version))
        if not matches['matches']:
            raise IntegrityFailure('Historical case events do not match current state')
        view=independent_review_view(connection,case_id,actor,settings=settings,budget_bytes=budget)
        case=get_case(connection,case_id,actor)
        cursor.execute(f'SELECT {_EVENT_DELTA} AS delta FROM review_event WHERE case_id=%s AND sequence<=%s ORDER BY sequence',(case_id,expected_version))
        events=[row['delta'] for row in cursor.fetchall()]
        basis={'contract_version':1,'case_version':expected_version,'last_event_sequence':expected_version,'case':case,'events':events}
        if view['rounds'] or case.get('provider_refs'):
            # One case-reader policy; acceptance is the immutable disclosure cutoff.
            basis['independent_reviews']={k:v for k,v in view.items() if k!='human_identity_eligible'}
            basis['independent_reviews']['disclosure_cutoff_case_version']=expected_version
        import json
        if len(json.dumps(basis,ensure_ascii=False).encode('utf-8'))+4096>budget:
            raise Capacity('Case review history exceeds the export input budget')
        identity=str(uuid4())
        cursor.execute("""INSERT INTO export_job(job_id,case_id,principal_id,pinned_version,last_event_sequence,basis_hash,basis,state)
            VALUES(%s,%s,%s,%s,%s,%s,%s,'queued') RETURNING *""",
            (identity,case_id,person.sub,expected_version,expected_version,canonical_id('case_export',basis),Jsonb(basis)))
        return response(cursor.fetchone())


def authorized_export(connection,identity,actor,lock=False):
    UUID(identity)
    row=CatalogReads(connection).one('SELECT * FROM export_job WHERE job_id=%s'+(' FOR UPDATE' if lock else ''),(identity,))
    person=principal(actor)
    if row['basis']['case'].get('oig_refs'):
        get_case(connection,str(row['case_id']),actor)
    authorize(person,row['basis']['case'])
    if row['basis'].get('independent_reviews'):
        get_case(connection,str(row['case_id']),actor)
        for review in row['basis']['independent_reviews']['rounds']:
            for scope in review['required_scopes']:person.require_scope(scope)
    return row


def get_export(connection,job_id,actor):
    row=authorized_export(connection,job_id,actor)
    current=CatalogReads(connection).one('SELECT version FROM review_case WHERE case_id=%s',(row['case_id'],))
    return response(row)|{'current_case_version':current['version']}


def download_export(connection,job_id,actor,*,summary=False,settings=None):
    with connection.transaction():
        row=authorized_export(connection,job_id,actor)
        if row['basis']['case'].get('oig_receipt'):
            from fraud_buster.oig import adjudication
            with connection.cursor(row_factory=dict_row) as cur:
                case=get_case(connection,str(row['case_id']),actor,lock=True)
                adjudication.require_current(cur,case,principal(actor),settings)
        from fraud_buster.automation.routing import check_access, policy
        if policy(settings):
            with connection.cursor(row_factory=dict_row) as cur:
                check_access(cur,settings,get_case(connection,str(row['case_id']),actor),principal(actor))
        if row['state']!='complete':
            raise IdempotencyConflict('Export is not complete')
        if any(not verify_bundle(item['bundle']) for item in row['basis']['case']['signals']) or not verify_cluster_refs(row['basis']['case']) or not verify_provider_refs(row['basis']['case']) or not verify_supplements(row['basis']['case']):
            raise IntegrityFailure('Pinned export evidence is unavailable')
        artifacts=[row['artifact']]+([row['summary_artifact']] if row.get('summary_artifact') else [])
        if sum(a['bytes'] for a in artifacts)>MAX_EXPORT_BYTES or any(not verify_artifact(a) for a in artifacts):
            raise IntegrityFailure('Export artifact is unavailable')
        artifact=row.get('summary_artifact') if summary else row['artifact']
        if artifact is None:raise NotFound('This historical export has no readable summary')
        try:
            with artifact_path(artifact).open('rb') as stream:content=stream.read(artifact['bytes']+1)
        except OSError: raise IntegrityFailure('Export artifact is unavailable') from None
        if len(content)!=artifact['bytes'] or hashlib.sha256(content).hexdigest()!=artifact['sha256']:
            raise IntegrityFailure('Export artifact changed during retrieval')
        # Authoritative audit records successful authenticated artifact retrieval.
        connection.execute('INSERT INTO export_download(download_id,job_id,actor) VALUES(%s,%s,%s)',(str(uuid4()),job_id,principal(actor).sub))
        return content


def download_summary_export(connection,job_id,actor,*,settings=None):
    return download_export(connection,job_id,actor,summary=True,settings=settings)
