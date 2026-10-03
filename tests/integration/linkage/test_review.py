"""Real PostgreSQL decisions must preserve cases, scope and immutable audit history."""
from copy import deepcopy
from uuid import uuid4
import pytest
import psycopg
from fiscal_sentry.contracts.errors import CapabilityBlocked, Forbidden, IdempotencyConflict, IntegrityFailure, StaleVersion
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.linkage.review import register_link_proposal, record_link_decision, get_link_proposal
from tests.unit.linkage.test_resolve import fixture, store, repin


def sample(tmp_path, scope=None):
    rows,cfg,root,_=fixture(tmp_path)
    observations=[rows[0],rows[2]]
    for row in observations:
        row['name']='Fictional review subject'
        if scope:
            row['scope']=scope;row['source_revision_id']=scope['revision_ids'][0]
        repin(row,root)
    scope=scope or cfg['scope']
    view_key=canonical_id('identity_view_scope',{k:scope[k] for k in ('dataset','program','provider_role','cohort')})
    graph={'contract_version':1,'cached_outputs':{},'assets':[
        {'asset_id':'counts','kind':'monthly','months':['2024-01'],'uses_references':False,'depends_on':[]},
        {'asset_id':'identity-counts','kind':'temporal','months':['2024-01'],'uses_references':True,'depends_on':['counts']},
        {'asset_id':'new-evidence','kind':'evidence','months':['2024-01'],'uses_references':False,'depends_on':['identity-counts']},
        {'asset_id':'new-model','kind':'model','months':['2024-01'],'uses_references':False,'depends_on':['identity-counts']}]}
    graph['base_fingerprints']={a['asset_id']:canonical_id('fixture_asset_inputs',{'asset_id':a['asset_id'],'source_revisions':scope['revision_ids'],'policy':'fixture-v1'}) for a in graph['assets']}
    payload={'contract_version':1,'activation':'fixture','proposal_version':1,'scope':scope,'view_key':view_key,
             'observations':observations,'policy_hash':'b'*64,'config_hash':'c'*64,
             'basis':'manual_fixture','dependencies':graph}
    evidence=store(root,payload)
    payload['evidence']=evidence
    payload['proposal_id']=canonical_id('link_proposal',payload)
    person={'sub':'fictional-reviewer','roles':['reviewer'],'data_scopes':[{k:scope[k] for k in ('dataset','program','provider_role','cohort')}]}
    admin=person|{'sub':'fictional-operator','roles':['administrator']}
    command={'command_id':str(uuid4()),'expected_view_version':0,'choice':'accept','reason':'Fictional independent identity review.'}
    return payload,person,admin,command,root


def register(db,tmp_path,scope=None):
    proposal,reviewer,operator,decision,root=sample(tmp_path,scope)
    registered=register_link_proposal(db,operator,proposal)
    return proposal,reviewer,decision,root,registered


def test_link_review_does_not_rewrite_old_evidence(api_env,tmp_path):
    from fiscal_sentry.cases.service import create_case
    e=api_env
    who={'sub':'fictional-analyst','roles':['analyst'],'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    signal=e['client'].get('/v1/signals',params={'snapshot':e['publication']['snapshot_id']}).json()['items'][0]['signal_id']
    case=create_case(e['db'],who,'linkage-case',{'signal_ids':[signal]})
    old=e['db'].execute('SELECT pinned FROM case_signal WHERE case_id=%s',(case['case_id'],)).fetchone()[0]
    p,actor,d,_,_=register(e['db'],tmp_path,e['scope'])
    result=record_link_decision(e['db'],actor,{'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)},d)
    assert e['db'].execute('SELECT pinned FROM case_signal WHERE case_id=%s',(case['case_id'],)).fetchone()[0]==old
    assert result['view_version']==1
    assert result['source_identifiers_modified'] is False
    assert result['invalidation']['invalidated_assets']==['identity-counts','new-evidence','new-model']
    assert result['invalidation']['retained_assets']==['counts']
    assert result['identity_view']['links'][0]['choice']=='accept'
    assert result['identity_view']['links'][0]['observations'][1]['npi_raw'] is None


def test_repeated_execution(db,tmp_path):
    p,actor,d,_,_=register(db,tmp_path)
    ref={'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)}
    first=record_link_decision(db,actor,ref,d)
    assert record_link_decision(db,actor,ref,d)==first
    assert db.execute('SELECT count(*) FROM link_decision').fetchone()[0]==1
    assert db.execute('SELECT count(*) FROM link_invalidation').fetchone()[0]==1
    with pytest.raises(IdempotencyConflict): record_link_decision(db,actor,ref,d|{'choice':'reject'})


def test_changed_input_version(db,tmp_path):
    p,actor,d,_,_=register(db,tmp_path)
    ref={'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)}
    first=record_link_decision(db,actor,ref,d)
    with pytest.raises(StaleVersion): record_link_decision(db,actor,ref,d|{'command_id':'new','choice':'reject'})
    with pytest.raises(StaleVersion): record_link_decision(db,actor,ref|{'proposal_hash':'d'*64},d|{'command_id':'new'})
    second=record_link_decision(db,actor,ref,d|{'command_id':'new','expected_view_version':1,'choice':'reject'})
    assert second['view_hash']!=first['view_hash']
    assert second['view_version']==2
    assert db.execute('SELECT payload FROM identity_view_version WHERE view_key=%s AND version=1',(p['view_key'],)).fetchone()[0]==first['identity_view']


def test_partial_failure_is_visible(db,tmp_path,monkeypatch):
    p,actor,d,_,_=register(db,tmp_path)
    ref={'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)}
    from fiscal_sentry.linkage import review
    def fail(*args): raise OSError('fictional invalidation failure')
    monkeypatch.setattr(review,'plan_link_invalidation',fail)
    with pytest.raises(OSError): record_link_decision(db,actor,ref,d)
    assert db.execute('SELECT count(*) FROM link_decision').fetchone()[0]==0
    assert db.execute('SELECT version FROM identity_view_head').fetchone()[0]==0
    monkeypatch.undo()
    from fiscal_sentry.storage.mounts import artifact_path
    artifact_path(p['observations'][0]['evidence']).unlink()
    with pytest.raises(IntegrityFailure): record_link_decision(db,actor,ref,d)
    assert db.execute('SELECT count(*) FROM link_decision').fetchone()[0]==0


@pytest.mark.parametrize('change',['scope','role'])
def test_unauthorized_review_is_denied(db,tmp_path,change):
    p,actor,d,_,_=register(db,tmp_path)
    who=actor|({'data_scopes':[]} if change=='scope' else {'roles':['analyst']})
    with pytest.raises(Forbidden):record_link_decision(db,who,{'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)},d)
    assert db.execute('SELECT count(*) FROM link_decision').fetchone()[0]==0


def test_audit_rows_are_append_only(db,tmp_path):
    p,actor,d,_,_=register(db,tmp_path)
    record_link_decision(db,actor,{'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)},d)
    for table in ['link_proposal','link_decision','identity_view_version','link_invalidation']:
        with pytest.raises(psycopg.errors.CheckViolation):
            with db.transaction():db.execute('DELETE FROM '+table)


def test_live_proposal_registration_is_blocked(db,tmp_path):
    p,actor,operator,_,root=sample(tmp_path)
    p['activation']='live'
    for row in p['observations']:row['activation']='live';repin(row,root)
    p['evidence']=store(root,{k:v for k,v in p.items() if k not in {'proposal_id','evidence'}})
    p['proposal_id']=canonical_id('link_proposal',{k:v for k,v in p.items() if k!='proposal_id'})
    with pytest.raises(CapabilityBlocked):register_link_proposal(db,operator,p)
    assert db.execute('SELECT count(*) FROM link_proposal').fetchone()[0]==0


def test_http_review_scope_role_and_body_are_enforced(api_env,tmp_path):
    e=api_env;p,actor,d,_,_=register(e['db'],tmp_path,e['scope']);path='/v1/link-proposals/'+p['proposal_id']
    assert e['client'].get(path).status_code==200
    view=e['client'].get(path).json()
    assert 'root' not in str(view) and 'uri' not in str(view)
    body={'proposal_hash':view['proposal_hash'],'decision':d}
    assert e['client'].post(path+'/decisions',json=body).status_code==403
    headers={'Authorization':'Bearer '+e['token'](roles=['reviewer'],sub='fictional-reviewer')}
    response=e['client'].post(path+'/decisions',json=body,headers=headers)
    assert response.status_code==200 and response.json()['view_version']==1
    denied={'Authorization':'Bearer '+e['token'](roles=['reviewer'],data_scopes=[])}
    assert e['client'].get(path,headers=denied).status_code==403
    assert e['client'].post(path+'/decisions',json=body,headers=denied).status_code==403
    assert e['client'].post(path+'/decisions',json=body|{'actor':actor},headers=headers).status_code==400


def test_database_failure_rolls_back_every_projection_and_event(db,tmp_path):
    p,actor,d,_,_=register(db,tmp_path)
    db.execute("CREATE FUNCTION fail_link_invalidation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'fixture failure' USING ERRCODE='23514'; END $$")
    db.execute('CREATE TRIGGER fail_link_outbox BEFORE INSERT ON link_invalidation FOR EACH ROW EXECUTE FUNCTION fail_link_invalidation()')
    with pytest.raises(psycopg.errors.CheckViolation):
        record_link_decision(db,actor,{'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)},d)
    assert db.execute('SELECT count(*) FROM link_decision').fetchone()[0]==0
    assert db.execute('SELECT count(*) FROM identity_view_version').fetchone()[0]==1
    assert db.execute('SELECT version FROM identity_view_head').fetchone()[0]==0


def test_concurrent_review_has_one_winner(db,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from psycopg import sql
    p,actor,d,_,_=register(db,tmp_path)
    schema=db.execute('SELECT current_schema()').fetchone()[0]
    def apply(index):
        with psycopg.connect(db.info.dsn,autocommit=True) as connection:
            connection.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
            try:return record_link_decision(connection,actor,{'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)},d|{'command_id':str(index)})
            except StaleVersion:return 'stale'
    with ThreadPoolExecutor(max_workers=2) as workers:results=list(workers.map(apply,[1,2]))
    assert sum(isinstance(r,dict) for r in results)==1
    assert results.count('stale')==1
    assert db.execute('SELECT count(*) FROM link_decision').fetchone()[0]==1


def test_contradictory_exact_identifiers_cannot_be_accepted(db,tmp_path):
    p,actor,operator,d,root=sample(tmp_path)
    p['observations'][1]['npi_raw']='1999999984';repin(p['observations'][1],root)
    p['evidence']=store(root,{k:v for k,v in p.items() if k not in {'proposal_id','evidence'}})
    p['proposal_id']=canonical_id('link_proposal',{k:v for k,v in p.items() if k!='proposal_id'})
    register_link_proposal(db,operator,p)
    ref={'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)}
    with pytest.raises(CapabilityBlocked):record_link_decision(db,actor,ref,d)
    assert db.execute('SELECT count(*) FROM link_decision').fetchone()[0]==0
    assert record_link_decision(db,actor,ref,d|{'choice':'reject'})['choice']=='reject'


def test_view_head_cannot_mix_hash_and_version(db,tmp_path):
    p,actor,d,_,_=register(db,tmp_path)
    zero=db.execute('SELECT view_hash FROM identity_view_head').fetchone()[0]
    record_link_decision(db,actor,{'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)},d)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with db.transaction():db.execute('UPDATE identity_view_head SET view_hash=%s WHERE view_key=%s',(zero,p['view_key']))


def test_changed_proposal_configuration_cannot_reuse_an_old_decision(db,tmp_path):
    p,actor,d,root,_=register(db,tmp_path)
    original={'proposal_id':p['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',p)}
    record_link_decision(db,actor,original,d)
    changed=deepcopy(p);changed['config_hash']='d'*64
    changed['evidence']=store(root,{k:v for k,v in changed.items() if k not in {'proposal_id','evidence'}})
    changed['proposal_id']=canonical_id('link_proposal',{k:v for k,v in changed.items() if k!='proposal_id'})
    operator=actor|{'roles':['administrator']}
    register_link_proposal(db,operator,changed)
    ref={'proposal_id':changed['proposal_id'],'proposal_hash':canonical_id('registered_link_proposal',changed)}
    with pytest.raises(IdempotencyConflict):record_link_decision(db,actor,ref,d)
    result=record_link_decision(db,actor,ref,d|{'command_id':'new-config','expected_view_version':1})
    assert result['view_version']==2
    assert result['identity_view']['links'][0]['config_hash']=='d'*64
