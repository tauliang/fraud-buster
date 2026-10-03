"""Real PostgreSQL case concurrency, provenance and second review contracts."""
from uuid import uuid4
import pytest
import psycopg
from fiscal_sentry.cases.service import create_case, get_case, list_events
from fiscal_sentry.cases.commands import apply_command
from fiscal_sentry.contracts.errors import Forbidden, StaleVersion, IdempotencyConflict


def actor(e, sub='fictional-analyst', roles=None):
    return {'sub':sub,'roles':roles or ['analyst'],'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}


def signal(e,index=0):
    return e['publication']['bundles'][index]['signal_id']


def new_case(e,**changes):
    return create_case(e['db'],actor(e),str(uuid4()),{'signal_ids':[signal(e)],**changes})


def command(e, case, kind, who=None, **params):
    body={'command_id':str(uuid4()),'type':kind,'expected_version':case['version'],
          'reason':'Fictional review explanation','evidence_refs':[], 'parameters':params}
    return apply_command(e['db'],case['case_id'],who or actor(e),body)


def reviewing(e):
    c=new_case(e)
    c=command(e,c,'triage')
    return command(e,c,'start_review')


def ready(e):
    c=reviewing(e)
    c=command(e,c,'request_external_readiness',conclusion='Requires independent examination')
    return command(e,c,'approve_readiness',actor(e,'fictional-reviewer',['reviewer']),basis_hash=c['approval_basis_hash'])


def test_case_conflict_and_second_review_basis(api_env):
    e=api_env; c=new_case(e)
    first={'command_id':str(uuid4()),'type':'add_note','expected_version':1,'reason':'Synthetic note', 'parameters':{'note':'Investigate counts'},'evidence_refs':[]}
    assert apply_command(e['db'],c['case_id'],actor(e),first)['version']==2
    with pytest.raises(StaleVersion):
        apply_command(e['db'],c['case_id'],actor(e),first|{'command_id':str(uuid4())})
    c=get_case(e['db'],c['case_id'],actor(e))
    c=command(e,c,'triage'); c=command(e,c,'start_review')
    c=command(e,c,'request_external_readiness',conclusion='Count lead requires review')
    with pytest.raises(Forbidden):
        command(e,c,'approve_readiness',actor(e,roles=['analyst','reviewer']),basis_hash=c['approval_basis_hash'])
    approved=command(e,c,'approve_readiness',actor(e,'fictional-reviewer',['reviewer']),basis_hash=c['approval_basis_hash'])
    assert approved['state']=='ready_for_external_review'


@pytest.mark.parametrize('body',[{}, {'signal_ids':[]}, {'signal_ids':['invalid']}, {'signal_ids':[], 'actor':'spoof'}, {'signal_ids':[], 'title':None}])
def test_invalid_or_missing_input(api_env,body):
    with pytest.raises(ValueError): create_case(api_env['db'],actor(api_env),'key',body)


def test_scope_and_provenance(api_env):
    e=api_env;c=new_case(e)
    assert c['signals'][0]['snapshot_id']==e['publication']['snapshot_id']
    assert c['signals'][0]['scope']['program']=='Medicaid'
    denied=actor(e);denied['data_scopes']=[]
    with pytest.raises(Forbidden): get_case(e['db'],c['case_id'],denied)
    with pytest.raises(Forbidden): create_case(e['db'],denied,'denied',{'signal_ids':[signal(e)]})
    with pytest.raises(Forbidden): command(e,c,'triage',actor(e,'unassigned'))
    with pytest.raises(Forbidden): command(e,c,'triage',actor(e,roles=['administrator']))


def test_material_note_invalidates_basis(api_env):
    e=api_env;c=ready(e);old=c['approval_basis_hash']
    c=command(e,c,'add_note',note='Corrected material conclusion',corrects_sequence=1)
    assert c['state']=='in_review' and c['approval_basis_hash'] is None
    assert c['readiness'] is None
    rows=e['db'].execute('SELECT basis_hash,valid FROM review_approval').fetchall()
    assert rows==[(old,False)]


def test_idempotent_creation_and_commands(api_env):
    e=api_env;a=actor(e);body={'signal_ids':[signal(e)]}
    c=create_case(e['db'],a,'create',body)
    assert create_case(e['db'],a,'create',body)==c
    with pytest.raises(IdempotencyConflict): create_case(e['db'],a,'create',body|{'title':'Changed'})
    b={'command_id':str(uuid4()),'type':'add_note','expected_version':1,'reason':'Note','evidence_refs':[],'parameters':{'note':'First'}}
    result=apply_command(e['db'],c['case_id'],a,b)
    assert apply_command(e['db'],c['case_id'],a,b)==result
    with pytest.raises(IdempotencyConflict): apply_command(e['db'],c['case_id'],a,b|{'reason':'Changed'})
    assert len(list_events(e['db'],c['case_id'],a))==2
    with pytest.raises(psycopg.errors.CheckViolation):
        e['db'].execute("UPDATE review_event SET reason='tampered'")


def test_assignment_is_audited_without_changing_basis(api_env):
    e=api_env;c=ready(e);old=c['approval_basis_hash']
    c=command(e,c,'assign',assignee='fictional-new')
    assert c['state']=='ready_for_external_review' and c['approval_basis_hash']==old
    with pytest.raises(Forbidden): command(e,c,'add_note',note='Old actor cannot edit')
    c=command(e,c,'return_to_review',actor(e,'fictional-new'))
    assert c['state']=='in_review'


@pytest.mark.parametrize('stage',['open','in_review','ready'])
def test_close_and_reopen(api_env,stage):
    e=api_env;c={'open':new_case,'in_review':reviewing,'ready':ready}[stage](e)
    bundle=c['signals'][0]['bundle_id']
    b={'command_id':str(uuid4()),'type':'close','expected_version':c['version'],'reason':'Synthetic explanation',
       'evidence_refs':[bundle],'parameters':{'disposition':'no_issue'}}
    c=apply_command(e['db'],c['case_id'],actor(e),b)
    assert c['state']=='closed' and c['disposition']=='no_issue'
    c=command(e,c,'reopen')
    assert c['state']=='in_review' and c['disposition'] is None
    assert list_events(e['db'],c['case_id'],actor(e))[-2]['result']['disposition']=='no_issue'


def test_attachment_pins_and_invalidates(api_env):
    e=api_env;c=ready(e)
    c=command(e,c,'attach_signal',signal_id=signal(e,1))
    assert len(c['signals'])==2 and c['state']=='in_review'
    with pytest.raises(IdempotencyConflict): command(e,c,'attach_signal',signal_id=signal(e,1))


@pytest.mark.parametrize('kind,params',[('start_review',{}),('approve_readiness',{'basis_hash':'a'*64}),('reopen',{}),('return_to_review',{}),('close',{'disposition':'duplicate'})])
def test_illegal_transitions(api_env,kind,params):
    e=api_env;c=new_case(e)
    with pytest.raises((IdempotencyConflict,Forbidden,ValueError)): command(e,c,kind,**params)


@pytest.mark.parametrize('change',[{'type':'unknown'},{'reason':''},{'expected_version':True},{'parameters':{'note':'x','actor':'spoof'}},{'evidence_refs':['a'*64]}, {'parameters':{'note':'x','corrects_sequence':999}}])
def test_invalid_command(api_env,change):
    e=api_env;c=new_case(e)
    b={'command_id':str(uuid4()),'type':'add_note','expected_version':1,'reason':'Valid','evidence_refs':[],'parameters':{'note':'Text'}}|change
    with pytest.raises((ValueError,IdempotencyConflict)): apply_command(e['db'],c['case_id'],actor(e),b)
    assert get_case(e['db'],c['case_id'],actor(e))['version']==1


def test_readiness_hash_includes_supporting_evidence(api_env):
    e=api_env;c=reviewing(e)
    c=command(e,c,'request_external_readiness',conclusion='Same conclusion')
    first=c['approval_basis_hash']
    b={'command_id':str(uuid4()),'type':'request_external_readiness','expected_version':c['version'],
       'reason':'Narrow supporting evidence','evidence_refs':[c['signals'][0]['bundle_id']],
       'parameters':{'conclusion':'Same conclusion'}}
    c=apply_command(e['db'],c['case_id'],actor(e),b)
    assert c['approval_basis_hash']!=first


def test_concurrent_commands_have_one_winner(api_env):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    e=api_env;c=new_case(e);barrier=Barrier(2)
    path=e['db'].execute('SHOW search_path').fetchone()[0]
    def writer(index):
        with psycopg.connect(e['db'].info.dsn,autocommit=True) as connection:
            connection.execute('SELECT set_config(\'search_path\',%s,false)',(path,))
            barrier.wait(timeout=10)
            try:
                return apply_command(connection,c['case_id'],actor(e),{'command_id':str(uuid4()),'type':'add_note',
                    'expected_version':1,'reason':'Concurrent review','evidence_refs':[],'parameters':{'note':str(index)}})['version']
            except StaleVersion: return 'stale'
    with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(writer,[1,2]))
    assert sorted(map(str,results))==['2','stale']
    assert len(list_events(e['db'],c['case_id'],actor(e)))==2


def test_case_commands_preserve_outer_rollback(api_env):
    e=api_env
    with pytest.raises(RuntimeError):
        with e['db'].transaction():
            c=new_case(e);command(e,c,'add_note',note='Rolled back')
            raise RuntimeError('Rollback fixture')
    assert e['db'].execute('SELECT count(*) FROM review_case').fetchone()==(0,)
    assert e['db'].execute('SELECT count(*) FROM review_event').fetchone()==(0,)


def test_duplicate_disposition_requires_authorized_other_case(api_env):
    e=api_env;other=new_case(e);c=new_case(e)
    c=command(e,c,'close',disposition='duplicate',duplicate_case_id=other['case_id'])
    assert c['state']=='closed' and c['disposition']=='duplicate'
    with pytest.raises(ValueError): list_events(e['db'],c['case_id'],actor(e),limit=101)


def test_retry_checks_actor_and_current_scope(api_env):
    e=api_env;c=new_case(e)
    b={'command_id':'retry','type':'add_note','expected_version':1,'reason':'Note','parameters':{'note':'Pinned'},'evidence_refs':[]}
    apply_command(e['db'],c['case_id'],actor(e),b)
    with pytest.raises(Forbidden): apply_command(e['db'],c['case_id'],actor(e,'another'),b)


@pytest.mark.parametrize('stage',['request','approve'])
def test_readiness_rejects_unavailable_evidence(api_env,stage):
    from fiscal_sentry.features.monthly import artifact_path
    from fiscal_sentry.contracts.errors import IntegrityFailure
    e=api_env;c=reviewing(e)
    if stage=='approve': c=command(e,c,'request_external_readiness',conclusion='Review frozen evidence')
    path=artifact_path(c['signals'][0]['bundle']['files'][0]['artifact']);original=path.read_bytes()
    try:
        path.unlink();path.write_bytes(b'Corrupt before readiness decision')
        with pytest.raises(IntegrityFailure):
            if stage=='request': command(e,c,'request_external_readiness',conclusion='Review frozen evidence')
            else: command(e,c,'approve_readiness',actor(e,'fictional-reviewer',['reviewer']),basis_hash=c['approval_basis_hash'])
        assert get_case(e['db'],c['case_id'],actor(e))['version']==c['version']
        assert e['db'].execute('SELECT count(*) FROM review_approval').fetchone()==(0,)
    finally: path.write_bytes(original);path.chmod(0o444)


@pytest.mark.parametrize('representation',['hex','uppercase'])
def test_duplicate_case_uuid_alias_is_rejected(api_env,representation):
    from uuid import UUID
    e=api_env;c=new_case(e)
    alias=UUID(c['case_id']).hex if representation=='hex' else c['case_id'].upper()
    with pytest.raises(ValueError): command(e,c,'close',disposition='duplicate',duplicate_case_id=alias)
    assert get_case(e['db'],c['case_id'],actor(e))['state']=='open'
