"""Private single-worker loop for accepted bounded queries and case exports."""
import os
from threading import Event
import psycopg
from psycopg.rows import dict_row
from fiscal_sentry.jobs.query_worker import run_query
from fiscal_sentry.cases.export_worker import run_export
from fiscal_sentry.operations.startup import load_settings


def work_once(connection,settings):
    # A session fence prevents duplicate service processes from racing claims.
    fence=1500150015
    if not connection.execute('SELECT pg_try_advisory_lock(%s)',(fence,)).fetchone()[0]:return {'status':'busy'}
    try:
        with connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute("""SELECT r.request_id,r.principal_id,r.scope FROM analysis_request r JOIN query_job q USING(request_id)
                WHERE r.endpoint='query' AND (q.status='queued' OR (q.status='running' AND q.lease_until<=now())) ORDER BY r.requested_at LIMIT 1""")
            row=cursor.fetchone()
            if row:
                who={'sub':row['principal_id'],'roles':['analyst'],'data_scopes':[{k:row['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
                return run_query(connection,str(row['request_id']),who,settings)
            cursor.execute("SELECT job_id FROM export_job WHERE state IN ('queued','running') ORDER BY job_id LIMIT 1")
            row=cursor.fetchone()
            if row:return run_export(connection,str(row['job_id']),settings['artifact_root'])
        return {'status':'idle'}
    finally:connection.execute('SELECT pg_advisory_unlock(%s)',(fence,))


def main(*,settings=None,stop=None,connection_factory=None):
    if settings is None:settings,_=load_settings(os.environ)
    if stop is None:
        stop=Event()
        import signal
        signal.signal(signal.SIGTERM,lambda *_:stop.set())
        signal.signal(signal.SIGINT,lambda *_:stop.set())
    factory=connection_factory or (lambda:psycopg.connect(settings['database_url'].get_secret_value(),autocommit=True))
    while not stop.is_set():
        with factory() as connection:
            if settings.get('local_demo'):
                connection.execute("INSERT INTO local_worker_heartbeat(worker_id,observed_at) VALUES('query-export',now()) ON CONFLICT(worker_id) DO UPDATE SET observed_at=now()")
            work_once(connection,settings)
        stop.wait(2)

if __name__=='__main__':main()
