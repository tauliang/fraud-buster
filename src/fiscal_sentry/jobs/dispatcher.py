"""Leased outbox dispatch; deterministic Dagster run identity reconciles lost ACKs."""
from uuid import UUID,uuid4,uuid5,NAMESPACE_URL
from psycopg.rows import dict_row
from fiscal_sentry.contracts.identity import canonical_id
from fiscal_sentry.contracts.errors import IntegrityFailure


class DagsterLauncher:
    """Operator supplies a job/config resolver and submission to its private daemon.

    Persistent instance storage is required in deployment. The submitter must
    reconcile the same Dagster run, never create another run for a retry.
    """
    def __init__(self,instance,job,config_resolver,submit,cancel=None):
        self.instance=instance;self.job=job;self.config=config_resolver;self.submit=submit;self.cancel=cancel

    def ensure_run(self,key,resolved):
        from dagster import DagsterRunStatus
        identity=str(uuid5(NAMESPACE_URL,'fiscal-sentry:'+key))
        pinned=canonical_id('dispatch_inputs',resolved)
        run=self.instance.get_run_by_id(identity)
        if run is None:
            try:
                run=self.instance.create_run_for_job(self.job,run_id=identity,run_config=self.config(resolved),
                    tags={'dagster/run_key':key,'fiscal_sentry/input_hash':pinned})
            except Exception:
                run=self.instance.get_run_by_id(identity)
                if run is None: raise
        if run.tags.get('fiscal_sentry/input_hash')!=pinned or run.tags.get('dagster/run_key')!=key:
            raise IntegrityFailure('Dagster run identity conflicts with pinned request')
        if run.status==DagsterRunStatus.NOT_STARTED: self.submit(run)
        return identity

    def cancel_run(self,key,resolved):
        from dagster import DagsterRunStatus
        identity=str(uuid5(NAMESPACE_URL,'fiscal-sentry:'+key))
        run=self.instance.get_run_by_id(identity)
        if run is None: return True
        if run.tags.get('fiscal_sentry/input_hash')!=canonical_id('dispatch_inputs',resolved):
            raise IntegrityFailure('Cancellation run differs from pinned request')
        if run.status in {DagsterRunStatus.SUCCESS,DagsterRunStatus.FAILURE,DagsterRunStatus.CANCELED}: return True
        if run.status==DagsterRunStatus.NOT_STARTED:
            self.instance.report_run_canceled(run)
            return True
        if self.cancel is None: self.instance.run_coordinator.cancel_run(identity)
        else: self.cancel(run)
        return self.instance.get_run_by_id(identity).status in {DagsterRunStatus.SUCCESS,DagsterRunStatus.FAILURE,DagsterRunStatus.CANCELED}


def _dispatch_once(connection,launcher,lease_seconds=30):
    if type(lease_seconds) is not int or not 1<=lease_seconds<=300: raise ValueError('Invalid dispatch lease')
    token=uuid4()
    with connection.transaction(),connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute('''SELECT o.*,r.resolved,r.status AS request_status,r.cancel_requested
            FROM request_outbox o JOIN analysis_request r USING(request_id)
            WHERE o.kind='analysis' AND r.status NOT IN ('complete','partial','failed','blocked','cancelled')
              AND (o.status='pending' OR (o.status='leased' AND o.lease_until<=now()) OR (o.status='acked' AND r.cancel_requested))
            ORDER BY r.requested_at,o.request_id FOR UPDATE OF o,r SKIP LOCKED LIMIT 1''')
        row=cursor.fetchone()
        if row is None: return {'status':'idle'}
        cursor.execute("UPDATE analysis_request SET status='dispatched',stage='dispatching' WHERE request_id=%s AND status='queued'",(row['request_id'],))
        cursor.execute("UPDATE request_outbox SET status='leased',lease_token=%s,lease_until=now()+(%s * interval '1 second'),attempts=attempts+1 WHERE request_id=%s",
            (token,lease_seconds,row['request_id']))
    # External submission is outside the operational transaction. A crash leaves
    # a recoverable lease; run-key reconciliation makes the next dispatch safe.
    try:
        if row['cancel_requested']:
            acknowledged=launcher.cancel_run(row['run_key'],row['resolved'])
            with connection.transaction():
                if acknowledged:
                    updated=connection.execute("UPDATE request_outbox SET status='cancelled',error_code=NULL WHERE request_id=%s AND lease_token=%s AND status='leased' RETURNING request_id",(row['request_id'],token)).fetchone()
                    if updated:
                        connection.execute("UPDATE analysis_request SET status='cancelled',stage='cancelled',error_code=NULL,completed_at=now() WHERE request_id=%s AND status NOT IN ('cancelled','complete','partial','failed','blocked')",(row['request_id'],))
                else:
                    updated=connection.execute("UPDATE request_outbox SET status='pending',error_code='cancel_pending' WHERE request_id=%s AND lease_token=%s AND status='leased' RETURNING request_id",(row['request_id'],token)).fetchone()
                    if updated: connection.execute("UPDATE analysis_request SET stage='cancelling' WHERE request_id=%s",(row['request_id'],))
            return {'status':('cancelled' if acknowledged else 'cancelling') if updated else 'lease_lost','request_id':str(row['request_id'])}
        execution=launcher.ensure_run(row['run_key'],row['resolved'])
    except IntegrityFailure:
        with connection.transaction():
            updated=connection.execute("UPDATE request_outbox SET status='acked',error_code='integrity_failure' WHERE request_id=%s AND lease_token=%s AND status='leased' RETURNING request_id",(row['request_id'],token)).fetchone()
            if updated:
                connection.execute("UPDATE analysis_request SET status='failed',stage='failed',error_code='integrity_failure',completed_at=now() WHERE request_id=%s AND status NOT IN ('cancelled','complete','partial','failed','blocked')",(row['request_id'],))
        return {'status':'failed','request_id':str(row['request_id']),'error_code':'integrity_failure'}
    except Exception:
        with connection.transaction():
            updated=connection.execute("UPDATE request_outbox SET status='pending',error_code='dispatch_unavailable' WHERE request_id=%s AND lease_token=%s AND status='leased' RETURNING request_id",(row['request_id'],token)).fetchone()
            if updated: connection.execute("UPDATE analysis_request SET stage='dispatch_retry',error_code='dispatch_unavailable' WHERE request_id=%s AND status='dispatched'",(row['request_id'],))
        return {'status':'retryable','request_id':str(row['request_id']),'error_code':'dispatch_unavailable'}
    with connection.transaction():
        updated=connection.execute("UPDATE request_outbox SET status='acked',error_code=NULL WHERE request_id=%s AND lease_token=%s AND status='leased' RETURNING request_id",(row['request_id'],token)).fetchone()
        if updated is None: return {'status':'lease_lost','request_id':str(row['request_id'])}
        connection.execute("UPDATE analysis_request SET status='dispatched',stage='dagster',error_code=NULL,execution_id=%s WHERE request_id=%s AND status='dispatched'",(execution,row['request_id']))
    return {'status':'dispatched','request_id':str(row['request_id']),'execution_id':execution}


# One analytical dispatcher in the initial pilot. Hold the session lock across
# the external RPC; an expired row lease cannot fence an RPC still in flight.
DISPATCH_FENCE=int(canonical_id('operational_lock',{'name':'analysis_dispatch_recovery'})[:15],16)


def dispatch_once(connection,launcher,lease_seconds=30):
    if not connection.execute('SELECT pg_try_advisory_lock(%s)',(DISPATCH_FENCE,)).fetchone()[0]:return {'status':'busy'}
    try:return _dispatch_once(connection,launcher,lease_seconds)
    finally:connection.execute('SELECT pg_advisory_unlock(%s)',(DISPATCH_FENCE,))
