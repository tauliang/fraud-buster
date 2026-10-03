from fiscal_sentry.jobs.requests import accept_request
from fiscal_sentry.operations.worker import work_once

def test_worker_executes_accepted_query(api_env):
    e=api_env;scope={k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}
    who={'sub':'fictional-worker','roles':['analyst'],'data_scopes':[scope]}
    body={'endpoint':'query','template_id':'provider_history_detail','snapshot_id':e['publication']['snapshot_id'],
        'parameters':{'role':'billing','dataset':'hcpcs','npi':e['publication']['bundles'][0]['candidate']['subject']['npi'],'start_month':'2018-01','end_month':'2020-01'}}
    request=accept_request(e['db'],who,'worker-fixture',body)
    result=work_once(e['db'],e['settings'])
    assert result['request_id']==request['request_id'] and result['status']=='complete'
    assert work_once(e['db'],e['settings'])=={'status':'idle'}

def test_worker_loop_stops_cleanly_after_accepted_export(api_env):
    from fiscal_sentry.cases.service import create_case
    from fiscal_sentry.cases.exports import request_export,get_export
    from fiscal_sentry.operations.worker import main
    from threading import Event,Timer
    import psycopg
    from psycopg import sql
    e=api_env;scope={k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}
    who={'sub':'fictional-loop','roles':['analyst'],'data_scopes':[scope]}
    case=create_case(e['db'],who,'loop-export',{'signal_ids':[e['publication']['bundles'][0]['signal_id']],'title':'Fictional worker export'})
    job=request_export(e['db'],case['case_id'],who,1)
    schema=e['db'].execute('SELECT current_schema()').fetchone()[0]
    def connect():
        db=psycopg.connect(e['db'].info.dsn,autocommit=True)
        db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
        return db
    stop=Event();timer=Timer(.2,stop.set);timer.start()
    try:main(settings=e['settings'],stop=stop,connection_factory=connect)
    finally:timer.cancel()
    assert get_export(e['db'],job['job_id'],who)['state']=='complete'


def test_local_worker_updates_health_while_using_existing_fence(api_env):
    from fiscal_sentry.operations.worker import main
    from threading import Event,Timer
    import psycopg
    from psycopg import sql
    e=api_env;schema=e['db'].execute('SELECT current_schema()').fetchone()[0]
    def connect():
        db=psycopg.connect(e['db'].info.dsn,autocommit=True)
        db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(schema)))
        return db
    stop=Event();timer=Timer(.2,stop.set);timer.start()
    try:main(settings=e['settings']|{'local_demo':True},stop=stop,connection_factory=connect)
    finally:timer.cancel()
    assert e['db'].execute("SELECT observed_at>now()-interval '10 seconds' FROM local_worker_heartbeat WHERE worker_id='query-export'").fetchone()==(True,)


def test_missing_or_expired_worker_heartbeat_is_unavailable(db):
    from fiscal_sentry.operations.local import worker_available
    assert worker_available(db) is False
    db.execute("INSERT INTO local_worker_heartbeat VALUES('query-export',now()-interval '121 seconds')")
    assert worker_available(db) is False
    db.execute("UPDATE local_worker_heartbeat SET observed_at=now()")
    assert worker_available(db) is True
