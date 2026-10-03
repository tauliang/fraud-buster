import importlib
from pathlib import Path
import pytest


def test_storage_initialization_is_private_idempotent_and_refuses_aliases(tmp_path):
    module=importlib.import_module('fiscal_sentry.operations.bootstrap')
    roots={name:tmp_path/name for name in ('raw','build','artifacts','secrets')}
    module.initialize_storage(roots,owner=None)
    before=(roots['secrets']/'identity'/'signing_key').read_bytes()
    module.initialize_storage(roots,owner=None)
    assert before==(roots['secrets']/'identity'/'signing_key').read_bytes()
    assert roots['build'].stat().st_mode & 0o777 == 0o700
    with pytest.raises(ValueError):module.initialize_storage(roots|{'raw':roots['build']},owner=None)
    alias=tmp_path/'alias';alias.symlink_to(roots['artifacts'],target_is_directory=True)
    with pytest.raises(ValueError):module.initialize_storage(roots|{'raw':alias},owner=None)
