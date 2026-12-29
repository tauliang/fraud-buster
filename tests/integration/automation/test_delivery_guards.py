"""Final release gate. A retry must never duplicate a case or erase an exception."""
from concurrent.futures import ThreadPoolExecutor
import psycopg
from psycopg import sql
import pytest
from fraud_buster.automation import surveillance,worker,preparation
from fraud_buster.contracts.errors import IntegrityFailure


def test_concurrent_delivery_and_crash(api_env,operator,policy,postgres_url,monkeypatch):
    conn=api_env['db']
    schema=conn.execute('SELECT current_schema()').fetchone()[0]
    def deliver(_):
        with psycopg.connect(postgres_url,autocommit=True) as c:
            c.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
            return worker.tick(c,operator,policy)
    with monkeypatch.context() as patch:
        def interrupt(*args,**kwargs):
            raise RuntimeError('aborted after intake')
        patch.setattr(preparation,'prepare',interrupt)
        with pytest.raises(RuntimeError):
            deliver(0)
    with ThreadPoolExecutor(max_workers=2) as pool:
        a,b=pool.map(deliver,range(2))
    assert a['event_id']==b['event_id']
    for table in ['surveillance_run','review_case','automation_packet']:
        assert conn.execute(sql.SQL('SELECT count(*) FROM {}').format(sql.Identifier(table))).fetchone()==(1,)


def test_manifest_failure_after_verified_poll(api_env,operator,policy,monkeypatch):
    conn=api_env['db']
    assert surveillance.poll(conn,operator,settings=policy|dict(mode='shadow'))['status']=='shadow'
    def missing(*args):
        raise IntegrityFailure('private filename')
    with monkeypatch.context() as patch:
        patch.setattr(surveillance.CatalogReads,'snapshot',missing)
        failed=surveillance.poll(conn,operator,settings=policy)
        assert failed['status']=='blocked' and 'private' not in str(failed)
    assert surveillance.poll(conn,operator,settings=policy)['status']=='complete'


def test_closed_case_receives_edition_event_without_new_alert(api_env,operator,policy,tmp_path):
    from independent_fixture import authority_settings
    policy=policy|authority_settings(api_env["settings"],tmp_path/"people.json")
    from tests.integration.cases.test_commands import new_case,command
    from fraud_buster.cases.service import get_case
    db=api_env['db']
    case=command(api_env,new_case(api_env),'close',disposition='insufficient_evidence')
    cid=case['case_id']
    old=dict(source='service',digest='1'*64,sequence=1,findings=['volume'])
    for ed in [old,dict(old,digest='2'*64,sequence=2)]:
        worker.tick(db,operator,policy|dict(editions={cid:[ed]}))
    assert get_case(db,cid,operator)['state']=='closed'
    assert db.execute("SELECT count(*) FROM review_task WHERE case_id=%s AND kind='proposed_reopening'",(cid,)).fetchone()==(1,)
