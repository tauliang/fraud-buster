"""Real PostgreSQL backup/isolated restore with portable immutable evidence."""
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg import sql
import pytest
from fiscal_sentry.operations.restore import backup_inventory,restore_inventory,restored_reads
from fiscal_sentry.cases.service import create_case,get_case
from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.evidence.verify import recompute


def fixture(e,tmp_path):
    who={'sub':'fictional-analyst','roles':['analyst'],'data_scopes':[{k:e['scope'][k] for k in ('dataset','program','provider_role','cohort')}]}
    case=create_case(e['db'],who,'restore-case',{'signal_ids':[e['publication']['bundles'][0]['signal_id']],'title':'Fictional restore acceptance'})
    root=tmp_path/'backup';root.mkdir()
    backup=backup_inventory(e['db'],{'backup_root':str(root),'max_rows':10000,'max_artifacts':1000})
    return backup,who,case


@pytest.fixture
def isolated(postgres_url,tmp_path):
    from psycopg.conninfo import make_conninfo
    name='restore_'+uuid4().hex
    with psycopg.connect(postgres_url,autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    dsn=make_conninfo(postgres_url,dbname=name)
    root=tmp_path/'restored';root.mkdir()
    try:yield {'database_url':dsn,'artifact_root':str(root),'isolated':True}
    finally:
        with psycopg.connect(postgres_url,autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


def test_restored_case_opens_original_evidence(api_env,tmp_path,isolated):
    backup,who,case=fixture(api_env,tmp_path)
    report=restore_inventory(backup,isolated)
    assert report['missing_referenced_artifacts']==[] and report['case_hashes_match'] is True
    assert report['state']=='verified' and report['event_hashes_match']
    with psycopg.connect(isolated['database_url'],autocommit=True) as db,restored_reads(backup,isolated):
        db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(backup['schema'])))
        assert get_case(db,case['case_id'],who)==case
        result=recompute(api_env['publication']['bundles'][0])
        assert result['trigger']==api_env['publication']['bundles'][0]['candidate']['trigger']


def test_invalid_or_missing_input(api_env,tmp_path,isolated):
    backup,_,_=fixture(api_env,tmp_path)
    with pytest.raises(ValueError):restore_inventory(backup,isolated|{'isolated':False})
    with pytest.raises(ValueError):restore_inventory(backup,isolated|{'database_url':api_env['db'].info.dsn})
    bad=deepcopy(backup);bad['database']['sha256']='9'*64
    with pytest.raises(IntegrityFailure):restore_inventory(bad,isolated)
    missing=deepcopy(backup);missing['objects'][0]['backup']['uri']='file:///missing'
    with pytest.raises(IntegrityFailure):restore_inventory(missing,isolated)


def test_scope_and_provenance(api_env,tmp_path,isolated):
    backup,who,case=fixture(api_env,tmp_path)
    report=restore_inventory(backup,isolated)
    assert report['backup_id']==backup['backup_id'] and report['scope_hashes']==backup['scope_hashes']
    with psycopg.connect(isolated['database_url'],autocommit=True) as db,restored_reads(backup,isolated):
        db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(backup['schema'])))
        from fiscal_sentry.contracts.errors import Forbidden
        with pytest.raises(Forbidden):get_case(db,case['case_id'],who|{'data_scopes':[]})
    with pytest.raises(ValueError):restore_inventory(backup,isolated)


def test_restored_reads_use_backup_objects_without_original_storage(api_env,tmp_path,isolated):
    backup,who,case=fixture(api_env,tmp_path);restore_inventory(backup,isolated)
    original=Path(api_env['publication']['context']['artifact_root']);hidden=original.with_name(original.name+'-hidden')
    original.rename(hidden)
    try:
        with psycopg.connect(isolated['database_url'],autocommit=True) as db,restored_reads(backup,isolated):
            db.execute(sql.SQL('SET search_path TO {}').format(sql.Identifier(backup['schema'])))
            assert get_case(db,case['case_id'],who)==case
            assert recompute(api_env['publication']['bundles'][0])['rows']>0
    finally:hidden.rename(original)

def test_default_public_schema_restores_into_empty_database(postgres_url,tmp_path,isolated):
    from psycopg.conninfo import make_conninfo
    name='public_backup_'+uuid4().hex
    with psycopg.connect(postgres_url,autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    try:
        with psycopg.connect(make_conninfo(postgres_url,dbname=name),autocommit=True) as source:
            source.execute('CREATE TABLE public.restore_fixture (id int PRIMARY KEY)')
            source.execute('INSERT INTO public.restore_fixture VALUES (1)')
            root=tmp_path/'public-backup';root.mkdir()
            backup=backup_inventory(source,{'backup_root':str(root)})
            assert backup['schema']=='public'
            assert restore_inventory(backup,isolated)['case_hashes_match']
            with psycopg.connect(isolated['database_url']) as target:
                assert target.execute('SELECT id FROM public.restore_fixture').fetchall()==[(1,)]
    finally:
        with psycopg.connect(postgres_url,autocommit=True) as admin:
            admin.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))
