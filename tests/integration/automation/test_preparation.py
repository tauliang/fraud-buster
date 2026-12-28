import pytest
from fraud_scout.automation import preparation, worker
from fraud_scout.contracts.errors import Forbidden


def test_packet(api_env,operator,policy):
    db=api_env['db']
    result=worker.tick(db,operator,policy)
    assert result['prepared']==1
    cid=str(db.execute('SELECT case_id FROM automation_packet').fetchone()[0])
    worker.tick(db,operator,policy)
    assert db.execute('SELECT count(*) FROM automation_packet').fetchone()==(1,)
    data=preparation.latest(db,cid,operator)
    assert data['packet']['facts'] and data['packet']['gaps']
    assert 'hypotheses' in data
    assert 'requests' in data
    assert 'payments' in data
    assert 'links' in data
    assert 'quality' in data
    assert 'brief' in data
    path='/v1/cases/'+cid+'/automation'
    read=api_env['client'].get(path)
    assert read.status_code==200,read.text[:200]
    assert read.json()['packet']['packet_id']==data['packet']['packet_id']
    with pytest.raises(Forbidden):
        preparation.latest(db,cid,operator|{'data_scopes':[]})
    api_env['client'].headers['Authorization']='Bearer '+api_env['token'](data_scopes=[])
    assert api_env['client'].get(path).status_code==403


def test_preflight_rejects_stale_case(api_env,operator,policy):
    from fraud_scout.cases.service import get_case
    from fraud_scout.contracts.errors import IntegrityFailure
    db=api_env['db']
    worker.tick(db,operator,policy)
    cid=str(db.execute('SELECT case_id FROM automation_packet').fetchone()[0])
    case=get_case(db,cid,operator)
    preparation.guard_handoff(db,case,operator)
    db.execute("UPDATE review_case SET payload=jsonb_set(payload,'{version}','999') WHERE case_id=%s",(cid,))
    with pytest.raises(IntegrityFailure):
        preparation.guard_handoff(db,case,operator)
