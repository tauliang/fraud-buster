"""Atomic creation and scoped operational reads of review cases."""
from uuid import UUID, uuid4
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from fraud_buster.api.auth import principal
from fraud_buster.api.catalog import CatalogReads, NotFound
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, IntegrityFailure
from fraud_buster.contracts.identity import canonical_id
from fraud_buster.evidence.verify import verify_bundle

Hash = str

class CreateCase(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    signal_ids: list[str] = Field(min_length=1, max_length=32)
    assignee: str = Field(default='', max_length=256)
    unassigned: bool = False
    title: str = Field(default='Untitled case', min_length=1, max_length=256)


def review_role(actor):
    if not set(actor.roles) & {'analyst','reviewer'}:
        raise Forbidden('A review role is required')


def authorize(actor, case):
    actor.require_action('read')
    scopes=[]
    if 'oig_refs' in case and not case['oig_refs']:
        raise Forbidden('Case source scopes are unavailable')
    for origin in ('signals','provider_refs','cluster_refs','supplements','oig_refs'):
        items=case.get(origin,[] if origin!='signals' else None)
        if not isinstance(items,list):raise Forbidden('Case source scopes are unavailable')
        for item in items:
            if not isinstance(item,dict):raise Forbidden('Case source scopes are unavailable')
            required=[item.get('scope')] if origin=='signals' else item.get('required_scopes')
            if not isinstance(required,list) or not required:raise Forbidden('Case source scopes are unavailable')
            for scope in required:
                if not isinstance(scope,dict) or any(not isinstance(scope.get(k),str) or not scope[k] for k in ('dataset','program','provider_role','cohort')):
                    raise Forbidden('Case source scopes are unavailable')
                scopes.append(scope)
    if not scopes:raise Forbidden('Case source scopes are unavailable')
    for scope in scopes:actor.require_scope(scope)


def get_case(connection, case_id, actor, lock=False):
    UUID(case_id); person = principal(actor)
    row = CatalogReads(connection).one('SELECT payload FROM review_case WHERE case_id=%s'+(' FOR UPDATE' if lock else ''),(case_id,))
    try:
        authorize(person, row['payload'])
    except Forbidden:
        if 'oig_refs' in row['payload']:
            raise NotFound('Entity is unavailable') from None
        raise
    return row['payload']


def pin_signal(connection, identity, actor):
    if len(identity)!=64 or any(c not in '0123456789abcdef' for c in identity):
        raise ValueError('Invalid signal ID')
    catalog=CatalogReads(connection)
    row=catalog.one('SELECT signal_id,snapshot_id,evidence_bundle_id,payload FROM signal WHERE signal_id=%s',(identity,))
    snapshot=catalog.snapshot(row['snapshot_id'],actor)
    scope=snapshot['context']['count_input']['ledger']['scope']
    bundle=catalog.one('SELECT payload FROM evidence_bundle WHERE bundle_id=%s',(row['evidence_bundle_id'],))['payload']
    if not verify_bundle(bundle):
        raise IntegrityFailure('Pinned signal evidence is unavailable')
    return {'signal_id':identity,'snapshot_id':row['snapshot_id'],'bundle_id':row['evidence_bundle_id'],
            'scope':scope,'signal':row['payload'],'bundle':bundle}


def insert_signal(cursor,case_id,item,actor):
    cursor.execute('''INSERT INTO case_signal(case_id,signal_id,snapshot_id,bundle_id,actor,pinned)
                   VALUES(%s,%s,%s,%s,%s,%s)''',(case_id,item['signal_id'],item['snapshot_id'],item['bundle_id'],actor,Jsonb(item)))


def event(cursor, case, actor, body, before, *, event_parameters=None):
    identity=str(uuid4())
    case=case|{'last_event_sequence':case['version'],'event_id':identity}
    cursor.execute('''INSERT INTO review_event(event_id,case_id,sequence,command_id,body_hash,actor,type,before_version,after_version,reason,evidence_refs,parameters,result)
        VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
        (identity,case['case_id'],case['version'],body['command_id'],canonical_id('case_command',body),actor,body['type'],before,case['version'],body['reason'],Jsonb(body['evidence_refs']),Jsonb(body['parameters'] if event_parameters is None else event_parameters),Jsonb(case)))
    cursor.execute('''UPDATE review_case SET state=%s,disposition=%s,assignee=%s,version=%s,approval_basis_hash=%s,payload=%s,updated_at=now() WHERE case_id=%s''',
        (case['state'],case['disposition'],case['assignee'],case['version'],case['approval_basis_hash'],Jsonb(case),case['case_id']))
    return case


def create_case(connection, actor, key, body, *, settings=None):
    person=principal(actor);review_role(person)
    if not isinstance(key,str) or not 1<=len(key)<=128 or key.strip()!=key:
        raise ValueError('Invalid idempotency key')
    normalized=CreateCase.model_validate(body).model_dump()
    if normalized['unassigned'] and normalized['assignee']:
        raise ValueError('Unassigned creation cannot specify an assignee')
    if not normalized['unassigned']:
        normalized.pop('unassigned')
    ids=normalized['signal_ids']
    if len(set(ids))!=len(ids):
        raise ValueError('Duplicate signal')
    for identity in ids:
        if len(identity)!=64 or any(c not in '0123456789abcdef' for c in identity):
            raise ValueError('Invalid signal ID')
    normalized['signal_ids']=sorted(ids)
    if not normalized['title'].strip():
        raise ValueError('Title is required')
    if normalized['assignee'] and not normalized['assignee'].strip():
        raise ValueError('Assignee is invalid')
    digest=canonical_id('case_creation',normalized)
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        lock=canonical_id('case_key',{'principal':person.sub,'key':key})
        cursor.execute('SELECT pg_advisory_xact_lock(%s)',(int(lock[:15],16),))
        cursor.execute('SELECT original_response,body_hash,payload FROM review_case WHERE principal_id=%s AND idempotency_key=%s',(person.sub,key))
        prior=cursor.fetchone()
        if prior:
            authorize(person,prior['payload'])
            if prior['body_hash']!=digest:
                raise IdempotencyConflict('Creation key was already used')
            return prior['original_response']
        items=[pin_signal(connection,i,person) for i in normalized['signal_ids']]
        case={'contract_version':1,'case_id':str(uuid4()),'version':1,'state':'open','disposition':None,
              'assignee':'' if normalized.get('unassigned') else normalized['assignee'] or person.sub,'title':normalized['title'],'signals':items,
              'notes':[],'readiness':None,'approval_basis_hash':None,'last_event_sequence':1}
        from fraud_buster.automation.routing import check_assignment
        if case['assignee']:
            check_assignment(cursor,settings,case,case['assignee'])
        cursor.execute('''INSERT INTO review_case(case_id,principal_id,idempotency_key,body_hash,original_response,state,assignee,version,payload)
            VALUES(%s,%s,%s,%s,%s,'open',%s,1,%s)''',(case['case_id'],person.sub,key,digest,Jsonb(case),case['assignee'],Jsonb(case)))
        for item in items: insert_signal(cursor,case['case_id'],item,person.sub)
        result=event(cursor,case,person.sub,{'command_id':'creation','type':'create','reason':'Case created','evidence_refs':[], 'parameters':normalized},0)
        cursor.execute('UPDATE review_case SET original_response=%s WHERE case_id=%s',(Jsonb(result),case['case_id']))
        return result


def list_events(connection,case_id,actor,after=0,limit=100):
    if type(after) is not int or after<0 or type(limit) is not int or not 1<=limit<=100:
        raise ValueError('Invalid event range')
    # Material writers take the same case lock before appending cumulative events.
    # Keep whole-case authorization and the complete event page on that row set.
    with connection.transaction(), connection.cursor(row_factory=dict_row) as cursor:
        get_case(connection,case_id,actor,lock=True)
        cursor.execute('SELECT * FROM review_event WHERE case_id=%s AND sequence>%s ORDER BY sequence LIMIT %s',(case_id,after,limit))
        return [{k:str(v) if k in {'event_id','case_id'} else v.isoformat() if k=='occurred_at' else v for k,v in row.items()} for row in cursor.fetchall()]
