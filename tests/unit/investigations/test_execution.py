import subprocess
from pathlib import Path
from importlib.metadata import version
import pytest
from fraud_scout.investigations.execution import verify_execution
from fraud_scout.investigations.io import digest


def repository(tmp_path):
    root=tmp_path/'repo';root.mkdir();(root/'src/fraud_scout').mkdir(parents=True);(root/'requirements').mkdir();(root/'config/adapters').mkdir(parents=True)
    (root/'src/fraud_scout/example.py').write_text('VALUE=1\n');(root/'requirements/models.lock').write_text('optional model lock fixture\n')
    (root/'uv.lock').write_text('\n'.join(f'[[package]]\nname="{p}"\nversion="{version(p)}"' for p in ('duckdb','pyarrow','pydantic','psutil')))
    def git(*args):return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.DEVNULL,text=True).strip()
    git('init');git('add','.');git('-c','user.name=Synthetic Test','-c','user.email=test@example.invalid','commit','-m','fixture')
    return root,dict(transform_commit=git('rev-parse','HEAD'),dependency_lock_hash=digest(root/'uv.lock'))


def test_changed_implementation_or_lock_cannot_reuse_completed_execution(tmp_path):
    root,cfg=repository(tmp_path);verify_execution(cfg,root)
    with pytest.raises(ValueError,match='lock identity'):verify_execution(cfg|dict(dependency_lock_hash='a'*64),root)
    (root/'src/fraud_scout/example.py').write_text('VALUE=2\n')
    with pytest.raises(ValueError,match='implementation differs'):verify_execution(cfg,root)
    (root/'src/fraud_scout/example.py').write_text('VALUE=1\n');(root/'src/fraud_scout/untracked.py').write_text('VALUE=3\n')
    with pytest.raises(ValueError,match='file set differs'):verify_execution(cfg,root)
    with pytest.raises(ValueError):verify_execution(cfg|dict(transform_commit='0'*40),root)
