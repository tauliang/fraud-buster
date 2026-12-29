import pytest
from fraud_buster.automation import surveillance as watch
from fraud_buster.catalog.publication import publish_snapshot
from fraud_buster.contracts.errors import Forbidden


def test_watch(api_env, operator, policy, monkeypatch):
    conn=api_env['db']
    def run(**args):
        return watch.poll(conn,operator,settings=policy|args)
    assert run(mode='paused')['status']=='paused'
    with pytest.raises(Forbidden):
        run(approved_channels=[])
    assert run(approved_rules=[])['status']=='shadow'
    first=run()
    assert first['status']=='complete',first
    assert run()['event_id']==first['event_id']
    assert first['counts']['triggered'] and first['counts']['evaluated']==first['counts']['enumerated']
    assert run(revision='p2')['counts']['evaluated']==0
    assert run(max_units=1,revision='budget')['status']=='partial'
    with pytest.raises(Forbidden):
        watch.poll(conn,operator|{'data_scopes':[]},settings=policy)
    publish_snapshot(conn,api_env['clean'],'pilot',1)
    assert run()['status']=='empty'
    publish_snapshot(conn,api_env['publication'],'pilot',2)
    assert run()['event_id']==first['event_id']
    with monkeypatch.context() as patch:
        patch.setattr(watch,'_load',lambda *args: (_ for _ in ()).throw(OSError()))
        assert run(revision='io')['status']=='retry'
        assert run(revision='io')['status']=='exhausted'
        assert run(revision='io')['attempts']==2
    assert run(revision='io',resume=True)['status']=='complete'
    monkeypatch.setattr(watch,'evaluate_growth',lambda *args:{})
    assert run(revision='bad',replay=True)['status']=='blocked'


def test_changed_month():
    old={('a','M','X'):{'2022-02':5}}
    new={('a','M','X'):{'2022-02':6}}
    assert watch.window(old, next(iter(old)), '2022-10')!=watch.window(new, next(iter(old)), '2022-10')
    assert watch.window(old, next(iter(old)), '2022-11')==watch.window(new, next(iter(old)), '2022-11')


def test_job(api_env, operator, policy, tmp_path, monkeypatch):
    import json
    import contextlib
    from fraud_buster.automation import worker
    config=tmp_path/'watch.json'
    config.write_text(json.dumps({'actor':operator,'settings':policy}))
    monkeypatch.setenv('FRAUD_BUSTER_WATCH_FILE',str(config))
    monkeypatch.setenv('FRAUD_BUSTER_DATABASE_URL','test')
    monkeypatch.setattr(worker.psycopg,'connect',lambda *a,**kw:contextlib.nullcontext(api_env['db']))
    worker.main()
    config.write_text(json.dumps({'actor':operator,'settings':policy|{'channel':'other','approved_channels':['other']}}))
    with pytest.raises(RuntimeError):
        worker.main()
