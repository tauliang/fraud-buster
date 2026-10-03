"""Isolated PostgreSQL, never a developer's case database."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from uuid import uuid4

import psycopg
from psycopg import sql
import pytest


@pytest.fixture(scope="session")
def postgres_url():
    configured = os.environ.get("FISCAL_TEST_DATABASE_URL")
    if configured:
        yield configured
        return
    if not shutil.which("initdb") or not shutil.which("pg_ctl"):
        pytest.fail("Install PostgreSQL binaries or supply an isolated FISCAL_TEST_DATABASE_URL")
    with tempfile.TemporaryDirectory(prefix="fs-pg-", dir="/tmp") as folder:
        root = Path(folder)
        data = root / "data"
        subprocess.run(["initdb", "-D", str(data), "-A", "trust", "-U", "postgres", "--locale=C", "--encoding=UTF8"],
                       check=True, capture_output=True, text=True)
        subprocess.run(["pg_ctl", "-D", str(data), "-l", str(root / "server.log"), "-o", f"-h '' -k {root}", "-w", "start"],
                       check=True, capture_output=True, text=True)
        try:
            yield f"host={root} dbname=postgres user=postgres"
        finally:
            subprocess.run(["pg_ctl", "-D", str(data), "-m", "fast", "-w", "stop"], check=True, capture_output=True)


@pytest.fixture
def db(postgres_url):
    schema = "test_" + uuid4().hex
    with psycopg.connect(postgres_url, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            with connection.transaction():
                for migration in sorted(Path('migrations').glob('*.sql')):
                    connection.execute(migration.read_text())
            yield connection
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
