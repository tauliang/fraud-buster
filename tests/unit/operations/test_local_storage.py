import importlib
from pathlib import Path
import pytest


def test_storage_initialization_is_private_idempotent_and_refuses_aliases(tmp_path):
    module=importlib.import_module('fraud_buster.operations.bootstrap')
    roots={name:tmp_path/name for name in ('raw','build','artifacts','secrets')}
    module.initialize_storage(roots,owner=None)
    before=(roots['secrets']/'identity'/'signing_key').read_bytes()
    module.initialize_storage(roots,owner=None)
    assert before==(roots['secrets']/'identity'/'signing_key').read_bytes()
    assert roots['build'].stat().st_mode & 0o777 == 0o700
    with pytest.raises(ValueError):module.initialize_storage(roots|{'raw':roots['build']},owner=None)
    alias=tmp_path/'alias';alias.symlink_to(roots['artifacts'],target_is_directory=True)
    with pytest.raises(ValueError):module.initialize_storage(roots|{'raw':alias},owner=None)


def test_storage_owner_and_private_secret_permission_validation(tmp_path):
    import os
    from fraud_buster.operations.bootstrap import initialize_storage,initialize_secrets
    roots={name:tmp_path/name for name in ('raw','build','artifacts','secrets')}
    initialize_storage(roots,owner=(os.getuid(),os.getgid()))
    assert (roots['secrets']/'identity').stat().st_uid==os.getuid()
    secret=roots['secrets']/'identity'/'cursor_secret';secret.chmod(0o644)
    with pytest.raises(ValueError,match='permissions'):initialize_secrets(roots['secrets']/'identity')
    with pytest.raises(ValueError):initialize_storage(roots|{'raw':Path('relative')},owner=None)


def test_initializer_command_prepares_only_declared_volumes(tmp_path):
    import os
    from fraud_buster.operations.bootstrap import main
    roots={name:tmp_path/name for name in ('raw','build','artifacts','secrets')}
    main(['init-storage'],roots=roots,owner=(os.getuid(),os.getgid()))
    assert (roots['secrets']/'identity'/'complete').read_text()=='1'
    with pytest.raises(ValueError):main(['unknown'])


def test_initializer_respects_the_existing_installation(tmp_path, monkeypatch):
    from urllib.parse import urlsplit
    from fraud_buster.operations.bootstrap import main

    monkeypatch.setenv('FRAUD_BUSTER_CONTAINER_ROOT', str(tmp_path))
    monkeypatch.setenv('FRAUD_BUSTER_POSTGRES_NAME', 'prior_catalog')
    main(['init-storage'], owner=None)
    secret = tmp_path / 'secrets/identity/database_url'
    previous = secret.read_text()
    assert urlsplit(previous).username == 'prior_catalog'
    assert urlsplit(previous).path == '/prior_catalog'
    main(['init-storage'], owner=None)
    assert secret.read_text() == previous
    assert (tmp_path / 'artifacts').is_dir()


def test_initializer_refuses_a_database_name_that_changes_the_url(tmp_path, monkeypatch):
    from fraud_buster.operations.bootstrap import main

    monkeypatch.setenv('FRAUD_BUSTER_CONTAINER_ROOT', str(tmp_path))
    monkeypatch.setenv('FRAUD_BUSTER_POSTGRES_NAME', 'prior@other/db')
    with pytest.raises(ValueError, match='database name'):
        main(['init-storage'], owner=None)
    assert not list(tmp_path.iterdir())
