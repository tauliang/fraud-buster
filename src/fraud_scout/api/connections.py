"""Exclusive HTTP connections; domain repositories still preserve caller nesting."""
from contextlib import contextmanager
import psycopg
from psycopg.pq import TransactionStatus


class HttpConnections:
    def __init__(self,services):
        self.factory=services.get('connection_factory')
        if self.factory is None:
            # The injected connection is a configuration prototype, never the
            # connection used by a request. Preserve its caller-owned transaction.
            prototype=services['connection']
            dsn=prototype.info.dsn
            search_path=prototype.execute('SHOW search_path').fetchone()[0]
            def fresh():
                connection=psycopg.connect(dsn,autocommit=True,connect_timeout=5)
                try:
                    connection.execute("SELECT set_config('search_path',%s,false)",(search_path,))
                    return connection
                except BaseException:
                    connection.close();raise
            self.factory=fresh

    @contextmanager
    def acquire(self):
        connection=self.factory()
        try:
            if connection.info.transaction_status!=TransactionStatus.IDLE:
                raise psycopg.OperationalError('HTTP connection is already owned by a transaction')
            connection.autocommit=True
            yield connection
        finally: connection.close()
