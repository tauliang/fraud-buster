"""Opt-in acceptance server with real source files and isolated PostgreSQL.

Run explicitly with HHS_DATA_ROOT set, then Playwright's real config. No fixture
observations or test endpoints are installed in the production application.
"""
import os
from pathlib import Path
import subprocess
from threading import Event, Thread

import psycopg
import uvicorn

from fraud_scout.api.catalog import CatalogReads
from fraud_scout.operations.demo_seed import seed_local_demo
from fraud_scout.operations.local import load_local_settings, make_local_app
from fraud_scout.operations.worker import main as worker
from tests.unit.operations.test_local_startup import env


def test_real_acceptance_server(db,tmp_path):
    raw=Path(os.environ['HHS_DATA_ROOT']).resolve(strict=True)
    commit=subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    values=env(tmp_path)|{'HHS_DATA_ROOT':str(raw),'FRAUD_SCOUT_REAL_DEMO':'true',
        'FRAUD_SCOUT_EXTERNAL_RAW':'true','FRAUD_SCOUT_SEED_DEMO':'false',
        'FRAUD_SCOUT_BUILD_COMMIT':commit,'FRAUD_SCOUT_ANALYTICS_MEMORY_LIMIT':'512MiB',
        'FRAUD_SCOUT_SPILL_LIMIT':'2GiB'}
    settings,secret=load_local_settings(values)
    # The db fixture already applies the same migrations in its isolated schema.
    settings.pop('migrations_root')
    receipt=seed_local_demo(db,settings)
    assert receipt['report']['signals']>0
    schema=db.execute('SELECT current_schema()').fetchone()[0]
    factory=lambda:psycopg.connect(db.info.dsn,options='-csearch_path='+schema,autocommit=True)
    stop=Event();thread=Thread(target=worker,kwargs={'settings':settings,'stop':stop,'connection_factory':factory},daemon=True)
    thread.start()
    app=make_local_app(settings,secret,{'catalog':CatalogReads(None),'connection_factory':factory})
    print('Real HHS acceptance ready:',receipt['report']['cohort_rows'],'original cells;',receipt['report']['signals'],'leads',flush=True)
    try:uvicorn.run(app,host='127.0.0.1',port=8182,log_level='warning')
    finally:stop.set();thread.join(timeout=10)
