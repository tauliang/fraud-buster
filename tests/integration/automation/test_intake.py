import pytest
from fraud_buster.automation import intake
from fraud_buster.automation.worker import tick
from fraud_buster.cases.service import get_case
from fraud_buster.contracts.errors import Forbidden


def test_intake(api_env, operator, policy):
    conn=api_env['db']
    result=tick(conn,operator,policy)
    assert result['intake']['created']==1
    assert tick(conn,operator,policy)['intake']==result['intake']
    assert tick(conn,operator,policy|dict(revision='v2'))['intake']['replay']>=1
    cid=str(conn.execute('select case_id from automation_intake limit 1').fetchone()[0])
    case=get_case(conn,cid,operator)
    assert case['state']=='open'
    items=intake.history(conn,cid,operator)
    assert api_env['client'].get('/v1/cases/'+cid+'/windows').json()['items']==items
    assert items[0]['action']=='created'
    with pytest.raises(Forbidden):
        intake.split(conn,cid,operator,items[0]['signal_id'],case['version'],'different episode')
    with pytest.raises(Forbidden):
        intake.history(conn,cid,operator|dict(data_scopes=[]))
    assert len(case['signals'])>=2
    if len(case['signals'])>=2:
        result=api_env['client'].post('/v1/cases/'+cid+'/windows/split',json=dict(
            signal_id=case['signals'][1]['signal_id'],expected_version=case['version'],reason='correct grouped window'))
        split=result.json()['case_id']
        assert len(get_case(conn,cid,operator)['signals'])==len(case['signals'])-1
        assert split!=cid and intake.history(conn,cid,operator)[-1]['action']=='split'
    assert tick(conn,operator,policy|dict(mode='shadow'))['status']=='shadow'


def test_conservative_matching():
    a=dict(subject=dict(npi='1234567893',code='X',program='M',role='billing'),
           scope=dict(dataset='hcpcs',program='M',cohort='test',provider_role='billing'),
           start_month='2018-01',end_month='2018-09')
    assert intake.matches(a,a)
    assert not intake.matches(a,a|dict(start_month='2018-10'))
    assert not intake.matches(a,a|dict(subject=a['subject']|dict(npi=None)))
    assert not intake.matches(a,a|dict(scope=a['scope']|dict(cohort='other')))
