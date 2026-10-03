"""Bootstrap must never replay or silently adopt an unknown catalog."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4
import importlib
import psycopg
from psycopg import sql
import pytest


def bootstrap(connection, settings):
    module=importlib.import_module('fiscal_sentry.operations.bootstrap')
    return module.bootstrap_local(connection,settings)


@pytest.fixture
def empty_catalog(postgres_url,tmp_path):
    name='empty_'+uuid4().hex
    with psycopg.connect(postgres_url,autocommit=True) as connection:
        connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(name)))
        connection.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(name)))
        migrations=tmp_path/'migrations';migrations.mkdir()
        (migrations/'001_test.sql').write_text('CREATE TABLE sample(value integer); INSERT INTO sample VALUES (7);')
        roots={key:tmp_path/key for key in ('raw_root','build_root','artifact_root')}
        for root in roots.values():root.mkdir()
        try:yield connection,roots|{'migrations_root':migrations},name
        finally:connection.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(name)))


def test_fresh_repeat_incremental(empty_catalog):
    db,settings,_=empty_catalog
    assert bootstrap(db,settings)=={'contract_version':1,'state':'initialized','migrations':1}
    assert bootstrap(db,settings)['migrations']==1
    assert db.execute('SELECT value FROM sample').fetchall()==[(7,)]
    (settings['migrations_root']/'002_next.sql').write_text('ALTER TABLE sample ADD COLUMN label text;')
    assert bootstrap(db,settings)['migrations']==2
    assert db.execute('SELECT value,label FROM sample').fetchall()==[(7,None)]


def test_checksum_removal_and_unknown_schema_fail_closed(empty_catalog):
    db,settings,_=empty_catalog;bootstrap(db,settings)
    migration=settings['migrations_root']/'001_test.sql'
    migration.write_text('DROP TABLE sample;')
    with pytest.raises(ValueError,match='checksum'):bootstrap(db,settings)
    migration.unlink()
    with pytest.raises(ValueError,match='missing'):bootstrap(db,settings)
    assert db.execute('SELECT value FROM sample').fetchone()==(7,)


def test_unknown_schema_is_not_adopted(empty_catalog):
    db,settings,_=empty_catalog;db.execute('CREATE TABLE someone_elses_data(value text)')
    with pytest.raises(ValueError,match='unknown|untracked'):bootstrap(db,settings)
    assert db.execute("SELECT to_regclass('local_migration')").fetchone()[0] is None


def test_failed_migration_rolls_back_and_retries(empty_catalog):
    db,settings,_=empty_catalog
    migration=settings['migrations_root']/'002_bad.sql'
    migration.write_text('CREATE TABLE partial(value text); SELECT 1/0;')
    with pytest.raises(psycopg.Error):bootstrap(db,settings)
    assert db.execute("SELECT to_regclass('partial')").fetchone()[0] is None
    migration.write_text('CREATE TABLE partial(value text);')
    assert bootstrap(db,settings)['migrations']==2


def test_concurrent_bootstrap_serializes(empty_catalog,postgres_url):
    _,settings,name=empty_catalog
    def run():
        with psycopg.connect(postgres_url,autocommit=True) as db:
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(name)))
            return bootstrap(db,settings)
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert [result['migrations'] for result in pool.map(lambda _:run(),range(2))]==[1,1]


def test_unwritable_storage_does_not_apply_migrations(empty_catalog):
    db,settings,_=empty_catalog
    settings['artifact_root'].chmod(0o500)
    try:
        with pytest.raises((PermissionError,ValueError)):bootstrap(db,settings)
        assert db.execute("SELECT to_regclass('sample')").fetchone()[0] is None
    finally:settings['artifact_root'].chmod(0o700)


def test_secrets_are_stable_private_and_partial_store_is_rejected(tmp_path):
    module=importlib.import_module('fiscal_sentry.operations.bootstrap')
    root=tmp_path/'secrets'
    module.initialize_secrets(root)
    before={p.name:p.read_bytes() for p in root.iterdir()}
    assert len(before['cursor_secret'])>=32
    assert b'PRIVATE KEY' in before['signing_key']
    assert (root/'signing_key').stat().st_mode & 0o777 == 0o600
    module.initialize_secrets(root)
    assert before=={p.name:p.read_bytes() for p in root.iterdir()}
    (root/'cursor_secret').unlink()
    with pytest.raises(ValueError,match='Incomplete'):module.initialize_secrets(root)


def test_readonly_migration_verification_detects_changed_image(empty_catalog):
    module=importlib.import_module('fiscal_sentry.operations.bootstrap')
    db,settings,_=empty_catalog;bootstrap(db,settings)
    module.verify_migrations(db,settings)
    (settings['migrations_root']/'001_test.sql').write_text('DROP TABLE sample')
    with pytest.raises(ValueError,match='checksum'):module.verify_migrations(db,settings)


def test_bootstrap_command_completes_a_real_catalog_without_secret_output(empty_catalog,capsys):
    from contextlib import contextmanager
    module=importlib.import_module('fiscal_sentry.operations.bootstrap')
    db,settings,_=empty_catalog
    (settings['migrations_root']/'002_receipt.sql').write_text('CREATE TABLE local_receipt(receipt_key text PRIMARY KEY,config_hash text,payload jsonb)')
    @contextmanager
    def connect():yield db
    module.main(['bootstrap'],settings=settings|{'seed_demo':False},connection_factory=connect)
    assert db.execute('SELECT payload FROM local_receipt').fetchone()[0]['state']=='unseeded'
    assert capsys.readouterr().out=='Local bootstrap completed: unseeded\n'


@pytest.mark.parametrize('statement',[
    'CREATE VIEW foreign_view AS SELECT 1 AS value',
    'CREATE DOMAIN foreign_domain AS text',
    "CREATE FUNCTION foreign_function() RETURNS integer LANGUAGE sql AS 'SELECT 1'",
])
def test_unknown_non_table_schema_objects_are_not_adopted(empty_catalog,statement):
    db,settings,_=empty_catalog;db.execute(statement)
    with pytest.raises(ValueError,match='unknown|untracked'):bootstrap(db,settings)
    assert db.execute("SELECT to_regclass('local_migration')").fetchone()[0] is None
