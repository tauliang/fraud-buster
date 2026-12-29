"""Scoped discovery precedes pagination; ownership changes serialize in PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from uuid import uuid4
import psycopg
from psycopg.types.json import Jsonb
import pytest
from fraud_buster.cases.service import create_case, get_case
from fraud_buster.cases.commands import apply_command, basis
from fraud_buster.cases.worklist import list_cases, related_cases
from fraud_buster.contracts.errors import Forbidden, IdempotencyConflict, StaleVersion

SECRET=b'worklist-fixture-secret-32-bytes!!'

def actor(e,sub='owner',roles=None):
    return dict(sub=sub,roles=roles or ['analyst'],data_scopes=[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}])

def create(e,**changes):
    return create_case(e['db'],actor(e),str(uuid4()),dict(signal_ids=[e['publication']['bundles'][0]['signal_id']],**changes))

def command(e,c,kind,who=None,reason='Explain operational decision',**params):
    return apply_command(e['db'],c['case_id'],who or actor(e),dict(command_id=str(uuid4()),expected_version=c['version'],type=kind,reason=reason,evidence_refs=[],parameters=params))

def listing(e,who=None,filters=None,cursor=None,limit=50):
    return list_cases(e['db'],who or actor(e),filters or {},cursor,limit,secret=SECRET)

def patch(e,c,**changes):
    payload=deepcopy(c);payload.update(changes)
    e['db'].execute('UPDATE review_case SET payload=%s WHERE case_id=%s',(Jsonb(payload),c['case_id']))
    return payload


def test_all_origin_scopes_apply_before_limit_total_and_related(api_env):
    e=api_env;denied=deepcopy(actor(e)['data_scopes'][0]);denied['cohort']='denied'
    for origin in ('signal','provider','cluster','missing'):
        c=create(e)
        if origin=='signal':
            pins=deepcopy(c['signals']);pins[0]['scope']=denied;patch(e,c,signals=pins)
        elif origin=='missing':patch(e,c,signals=[],provider_refs=[dict(dossier_id='d'*64)])
        else:patch(e,c,**{origin+'_refs':[dict(required_scopes=[actor(e)['data_scopes'][0],denied],dossier_id='d'*64)]})
    visible=[create(e) for _ in range(3)]
    page=listing(e,limit=2)
    assert page['total']==3 and [r['case_id'] for r in page['items']]==[r['case_id'] for r in visible[:2]]
    assert page['next_cursor']
    command(e,visible[0],'set_priority',priority='high')
    tail=listing(e,cursor=page['next_cursor'],limit=2)
    assert [r['case_id'] for r in tail['items']]==[visible[2]['case_id']] and tail['next_cursor'] is None
    related=related_cases(e['db'],actor(e),dict(signal_id=visible[0]['signals'][0]['signal_id']),None,2,secret=SECRET)
    assert related['total']==3 and len(related['items'])==2
    assert listing(e,who=actor(e,roles=['administrator'])|dict(data_scopes=[]))['total']==0
    assert related_cases(e['db'],actor(e)|dict(data_scopes=[]),dict(dossier_id='d'*64),None,50,secret=SECRET)['items']==[]


def test_filters_and_cursor_binding(api_env):
    e=api_env;c=create(e);other=create(e,unassigned=True)
    c=command(e,c,'set_priority',priority='urgent')
    for filters in [dict(view='mine'),dict(assignee='owner'),dict(priority='urgent'),dict(state='open'),dict(billing_npi=c['signals'][0]['signal']['subject']['npi']),dict(code=c['signals'][0]['signal']['subject']['code']),dict(end_month=c['signals'][0]['signal']['end_month'])]:
        assert c['case_id'] in [r['case_id'] for r in listing(e,filters=filters)['items']]
    assert [r['case_id'] for r in listing(e,filters=dict(view='unassigned'))['items']]==[other['case_id']]
    assert listing(e,filters=dict(view='awaiting-review'))['total']==0
    assert listing(e,filters=dict(disposition='no_issue'))['total']==0
    token=listing(e,limit=1)['next_cursor']
    for who,filters in [(actor(e,'other'),{}),(actor(e)|dict(data_scopes=[]),{}),(actor(e),dict(priority='high'))]:
        with pytest.raises(ValueError):listing(e,who=who,filters=filters,cursor=token)
    with pytest.raises(ValueError):listing(e,cursor=token+'tampered')
    assert listing(e,filters=dict(priority='normal'))['total']==1


@pytest.mark.parametrize('filters', [dict(unknown='x'),dict(view='invalid'),dict(priority='score'),dict(state='unknown'),dict(disposition='unknown'),dict(billing_npi='x'),dict(code='bad code'),dict(end_month='2024-13'),dict(assignee=' '),dict(view='mine',assignee='other')])
def test_invalid_filters_fail(api_env,filters):
    with pytest.raises(ValueError):listing(api_env,filters=filters)


@pytest.mark.parametrize('limit',[0,101,True])
def test_bounded_list(api_env,limit):
    with pytest.raises(ValueError):listing(api_env,limit=limit)


def test_atomic_claim_and_scoped_reassignment(api_env):
    e=api_env;c=create(e,unassigned=True);assert c['assignee']==''
    path=e['db'].execute('SHOW search_path').fetchone()[0];barrier=Barrier(2)
    def claim(index):
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as db:
            db.execute("SELECT set_config('search_path',%s,false)",(path,));barrier.wait(timeout=10)
            try:
                return apply_command(db,c['case_id'],actor(e,f'claimant-{index}'),dict(command_id=str(uuid4()),expected_version=1,type='claim',reason='Begin investigation',parameters={}))
            except (StaleVersion,IdempotencyConflict):return None
    with ThreadPoolExecutor(2) as pool:results=list(pool.map(claim,range(2)))
    winners=[r for r in results if r];assert len(winners)==1
    owned=winners[0];owner=actor(e,owned['assignee'])
    with pytest.raises(Forbidden):command(e,owned,'assign',actor(e,'stranger'),assignee='new')
    with pytest.raises(Forbidden):command(e,owned,'unassign',actor(e,'stranger'))
    admin=actor(e,'administrator',['administrator'])
    with pytest.raises(Forbidden):command(e,owned,'assign',admin|dict(data_scopes=[]),assignee='new')
    moved=command(e,owned,'assign',admin,assignee='new')
    assert moved['assignee']=='new'
    unassigned=command(e,moved,'unassign',actor(e,'new'));assert unassigned['assignee']==''
    assert command(e,unassigned,'claim')['assignee']=='owner'
    with pytest.raises(IdempotencyConflict):command(e,get_case(e['db'],c['case_id'],actor(e)),'claim')


def test_priority_is_audited_nonmaterial_and_requires_reason(api_env):
    e=api_env;c=create(e);before=basis(c,'Conclusion',[])
    for reason in ('',' '):
        with pytest.raises(ValueError):command(e,c,'set_priority',reason=reason,priority='high')
    with pytest.raises(Forbidden):command(e,c,'set_priority',actor(e,'other'),priority='high')
    with pytest.raises(ValueError):command(e,c,'set_priority',priority='score')
    c=command(e,c,'set_priority',priority='high');assert c['priority']=='high' and basis(c,'Conclusion',[])==before
    row=e['db'].execute('SELECT actor,reason,parameters FROM review_event WHERE case_id=%s AND sequence=2',(c['case_id'],)).fetchone()
    assert row==('owner','Explain operational decision',dict(priority='high'))
    with pytest.raises(psycopg.errors.GeneratedAlways):e['db'].execute('UPDATE review_case SET queue_ordinal=queue_ordinal+100 WHERE case_id=%s',(c['case_id'],))


def test_explicit_unassigned_preserves_legacy_creation_hash(api_env):
    e=api_env;body=dict(signal_ids=[e['publication']['bundles'][0]['signal_id']]);key=str(uuid4())
    c=create_case(e['db'],actor(e),key,body)
    assert create_case(e['db'],actor(e),key,body|dict(unassigned=False))==c
    with pytest.raises(ValueError):create(e,assignee='other',unassigned=True)
    assert c['assignee']=='owner' and 'priority' not in c


def test_worklist_and_related_http_route_and_validation(api_env):
    e=api_env;c=create(e);client=e['client'];client.headers['Authorization']='Bearer '+e['token'](sub='owner')
    response=client.get('/v1/cases?view=mine');assert response.status_code==200 and response.json()['total']==1
    response=client.get('/v1/related-cases',params=dict(signal_id=c['signals'][0]['signal_id']));assert response.status_code==200 and response.json()['items'][0]['case_id']==c['case_id']
    for params in [{},dict(signal_id='bad'),dict(signal_id='a'*64,dossier_id='b'*64)]:
        assert client.get('/v1/related-cases',params=params).status_code==400
    for query in ['limit=101','priority=invalid','view=bad','cursor=bad','unknown=x']:
        assert client.get('/v1/cases?'+query).status_code==400
    client.headers['Authorization']='Bearer '+e['token'](data_scopes=[])
    assert client.get('/v1/cases').json()['total']==0

@pytest.mark.parametrize('change',[
    dict(signals=None), dict(signals={}), dict(signals=[]),
    dict(provider_refs=[dict(required_scopes=[])]), dict(cluster_refs=[{}]),
    dict(provider_refs=[dict(required_scopes=[dict(dataset='hcpcs')])]),
])
def test_missing_scope_metadata_denies_filtered_discovery(api_env,change):
    e=api_env;patch(e,create(e),**change)
    assert listing(e,filters=dict(code='A0001'))['total']==0
    assert related_cases(e['db'],actor(e),dict(signal_id='a'*64),None,50,secret=SECRET)['total']==0


def test_priority_and_assignment_preserve_requested_and_approved_basis(api_env):
    e=api_env;c=create(e);c=command(e,c,'triage');c=command(e,c,'start_review');c=command(e,c,'request_external_readiness',conclusion='Independent review needed')
    pending = listing(e,filters=dict(view='awaiting-review'))
    assert pending['total'] == 1
    assert pending['items'][0]['awaiting_readiness'] is True
    assert 'readiness' not in pending['items'][0]
    assert listing(e)['items'][0] == pending['items'][0]
    c=command(e,c,'approve_readiness',actor(e,'reviewer',['reviewer']),basis_hash=c['approval_basis_hash'])
    assert 'awaiting_readiness' not in listing(e)['items'][0]
    assert listing(e,filters=dict(view='awaiting-review'))['total'] == 0
    original=c['approval_basis_hash'];c=command(e,c,'set_priority',priority='urgent');c=command(e,c,'unassign')
    assert c['readiness'] and c['approval_basis_hash']==original and c['state']=='ready_for_external_review'
    c=command(e,c,'claim',actor(e,'next'));c=command(e,c,'assign',actor(e,'next'),assignee='last')
    assert c['approval_basis_hash']==original and e['db'].execute('SELECT valid FROM review_approval').fetchone()==(True,)


def test_cursor_scope_order_is_canonical_and_retries_keep_ownership(api_env):
    e=api_env;c=create(e,unassigned=True);create(e)
    body=dict(command_id=str(uuid4()),expected_version=1,type='claim',reason='Own this work',parameters={})
    owned=apply_command(e['db'],c['case_id'],actor(e),body)
    command(e,owned,'assign',assignee='next')
    assert apply_command(e['db'],c['case_id'],actor(e),body)==owned
    with pytest.raises(Forbidden):apply_command(e['db'],c['case_id'],actor(e,'other'),body)
    page=listing(e,limit=1)
    with pytest.raises(ValueError):related_cases(e['db'],actor(e),dict(signal_id=c['signals'][0]['signal_id']),page['next_cursor'],50,secret=SECRET)
    with pytest.raises(ValueError):listing(e,filters=dict(end_month='0000-01'))
    assert e['client'].get('/v1/cases?limit=1&limit=2').status_code==400

@pytest.mark.parametrize('error,status,code',[
    (psycopg.OperationalError('private database diagnostic'),503,'dependency_unavailable'),
    (RuntimeError('private programming diagnostic'),500,'internal_failure'),
])
def test_worklist_errors_use_safe_api_envelopes(api_env,monkeypatch,error,status,code):
    from fastapi.testclient import TestClient
    from fraud_buster.api import worklist_routes
    def fail(*args,**kwargs):raise error
    monkeypatch.setattr(worklist_routes,'list_cases',fail)
    with TestClient(api_env['app'],raise_server_exceptions=False) as client:
        response=client.get('/v1/cases',headers=dict(Authorization='Bearer '+api_env['token']()))
    assert response.status_code==status and response.json()['code']==code
    assert 'private' not in response.text and response.headers['X-Request-ID']


def test_worklist_requires_a_server_cursor_secret(api_env):
    from fraud_buster.api.app import create_app
    for secret in (None,b'short','not bytes'):
        with pytest.raises(ValueError):create_app(api_env['settings'],api_env['services']|dict(cursor_secret=secret))


def test_cluster_only_cases_remain_in_general_queues_without_invented_subject_tuple(api_env):
    e=api_env;c=create(e);subject=c['signals'][0]['signal']['subject'];month=c['signals'][0]['signal']['end_month']
    patch(e,c,signals=[],cluster_refs=[dict(required_scopes=actor(e)['data_scopes'],bundle=dict(assessment=dict(members=[subject['npi']],scope=dict(service_month=month)),source_hcpcs=[subject['code']]))])
    assert [row['case_id'] for row in listing(e,filters=dict(state='open',assignee='owner',priority='normal'))['items']]==[c['case_id']]
    # Aggregate member/code membership cannot assert this provider/code/window tuple.
    for filters in [dict(billing_npi=subject['npi']),dict(code=subject['code']),dict(end_month=month),dict(billing_npi=subject['npi'],code=subject['code'],end_month=month)]:
        assert listing(e,filters=filters)['total']==0
