import pytest
from fraud_buster.automation import links
from fraud_buster.cases.service import create_case
from fraud_buster.contracts.errors import Forbidden, StaleVersion


def test_scoped(api_env,operator):
    db=api_env['db']
    def new(index):
        return create_case(db,operator,str(index),dict(signal_ids=[api_env['publication']['bundles'][index]['signal_id']]))
    a,b=new(0),new(1)
    cid=a['case_id']
    result=links.find(db,a,operator)
    assert result['matches'][0]['kind']=='same provider'
    assert result['matches'][0]['case_id']==b['case_id']
    with pytest.raises(Forbidden):
        links.find(db,a,operator|{'data_scopes':[]})
    args=dict(other=b['case_id'],decision='confirm',reason='same billing identity',expected_version=1)
    with pytest.raises(StaleVersion):
        links.decide(db,cid,operator,args|dict(expected_version=2))
    with pytest.raises(Forbidden):
        links.decide(db,cid,operator|dict(sub='other'),args)
    with pytest.raises(ValueError):
        links.decide(db,cid,operator,args|dict(reason=' '))
    for decision in ['confirm','dismiss','correct']:
        links.decide(db,cid,operator,args|dict(decision=decision))
        assert links.find(db,a,operator)['matches'][0]['state']==decision
    assert db.execute('SELECT count(*) FROM automation_relationship').fetchone()[0]==3


def test_similarity():
    a=dict(npi='a',code='X',program='M',role='billing',start='2021-01',end='2021-09',ref='e',edges=set())
    b=a|dict(npi='b')
    assert links.compare(a,b)['kind']=='similar procedure window'
    assert links.compare(a,b|dict(npi=None)) is None
    assert links.compare(a,b|dict(start='2021-10')) is None
    assert links.compare(a|dict(edges={'site'}),b|dict(edges={'site'}))['kind']=='shared verified relationship'
    assert links.compare(a,b|dict(program='other')) is None
