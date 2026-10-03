"""Run sequential dbt writes against one private analytical database."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess

import duckdb

from fiscal_sentry.contracts.errors import IdempotencyConflict, IntegrityFailure


@contextmanager
def database_writer(folder):
    fd=os.open(folder/'dbt-writer.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise IdempotencyConflict('Private database already has a dbt writer') from exc
        yield
    finally:
        os.close(fd)


def run_dbt(folder,qualified,limits):
    with database_writer(folder):
        return _execute(folder,qualified,limits)


def _execute(folder,qualified,limits):
    # A unique temporary database has one writer. Pipeline execution additionally
    # fences the whole attempt, including this subprocess, in iteration 06.
    project=Path(__file__).parents[3]
    if not (project/'dbt_project.yml').exists():
        project=Path(__file__).parents[1]/'features'/'dbt'
    shutil.copyfile(project/'dbt_project.yml',folder/'dbt_project.yml')
    shutil.copytree(project/'models',folder/'models')
    profile={'fiscal_sentry':{'target':'build','outputs':{'build':{'type':'duckdb',
        'path':str(folder/'counts.duckdb'),'threads':limits.threads,'settings':{
        'memory_limit':f'{limits.memory_mb}MB','max_temp_directory_size':f'{limits.spill_mb}MB',
        'temp_directory':str(folder/'spill')}}}}}
    (folder/'profiles.yml').write_text(json.dumps(profile))
    executable=shutil.which('dbt')
    if executable is None:
        raise RuntimeError('Locked dbt executable is unavailable')
    variables={'qualified_path':"'"+str(qualified).replace("'","''")+"'"}
    execution=subprocess.run([executable,'build','--project-dir',str(folder),'--profiles-dir',str(folder),
        '--vars',json.dumps(variables),'--no-use-colors'],cwd=folder,capture_output=True,text=True,
        timeout=limits.timeout_seconds)
    (folder/'dbt-output.log').write_text(execution.stdout+execution.stderr)
    if execution.returncode!=0:
        raise IntegrityFailure('dbt count build or contract checks failed')
    results=json.loads((folder/'target/run_results.json').read_text())
    if not results['results'] or any(r['status'] not in ('success','pass') for r in results['results']):
        raise IntegrityFailure('dbt emitted incomplete or failed checks')
    with duckdb.connect(str(folder/'counts.duckdb'),read_only=True) as db:
        return db.execute('select * from hcpcs_monthly order by billing_npi, program, hcpcs, month').to_arrow_table()


