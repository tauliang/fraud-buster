import pytest
from fraud_buster.automation import preparation, worker
from fraud_buster.contracts.errors import Forbidden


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
    from fraud_buster.cases.service import get_case
    from fraud_buster.contracts.errors import IntegrityFailure
    db=api_env['db']
    worker.tick(db,operator,policy)
    cid=str(db.execute('SELECT case_id FROM automation_packet').fetchone()[0])
    case=get_case(db,cid,operator)
    preparation.guard_handoff(db,case,operator)
    db.execute("UPDATE review_case SET payload=jsonb_set(payload,'{version}','999') WHERE case_id=%s",(cid,))
    with pytest.raises(IntegrityFailure):
        preparation.guard_handoff(db,case,operator)


def test_unresolved_gaps_block_false_clearance_but_permit_insufficient_evidence(api_env):
    from uuid import uuid4
    from tests.integration.cases.test_commands import reviewing,actor
    from fraud_buster.cases.commands import apply_command
    from fraud_buster.contracts.errors import IdempotencyConflict
    c=reviewing(api_env)
    who=actor(api_env)
    conn=api_env['db']
    preparation.prepare(conn,c['case_id'],who,dict(as_of='2026-10-20'))
    def close(disposition):
        return apply_command(conn,c['case_id'],who,dict(type='close',command_id=str(uuid4()),
            expected_version=c['version'],evidence_refs=[c['signals'][0]['bundle_id']],
            reason='Records unavailable after documented review',parameters=dict(disposition=disposition)))
    with pytest.raises(IdempotencyConflict):
        close('no_issue')
    assert close('insufficient_evidence')['state']=='closed'


def test_first_pass_does_not_reveal_automated_conclusions(api_env,tmp_path):
    from uuid import uuid4
    from tests.integration.cases.test_commands import reviewing,actor
    from fraud_buster.cases.independent import start_independent_review
    from independent_fixture import authority_settings
    c=reviewing(api_env)
    who=actor(api_env)
    conn=api_env['db']
    settings=authority_settings(api_env['settings'],tmp_path/'authority.json')
    start_independent_review(conn,c['case_id'],who,dict(expected_version=c['version'],
        command_id=str(uuid4()),reviewers=['r2','r3']),settings=settings)
    preparation.prepare(conn,c['case_id'],who,dict(as_of='2026-10-20'))
    assert preparation.latest(conn,c['case_id'],actor(api_env,'r2',['reviewer']),settings) is None
