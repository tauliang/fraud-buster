"""Bind checkpoint reuse to the actual declared implementation and locked runtime."""
import subprocess,tomllib
from pathlib import Path
from importlib.metadata import version
from fraud_scout.investigations.io import digest
from fraud_scout.models.experiments import _model_lock


def verify_execution(config,repository=None):
    root=Path(repository or Path(__file__).resolve().parents[3])
    commit=config['transform_commit']
    try:
        tracked=subprocess.check_output(['git','ls-tree','-r','--name-only',commit,'src/fraud_scout','requirements/models.lock','uv.lock','config/adapters'],cwd=root,stderr=subprocess.DEVNULL,text=True).splitlines()
        current={str(p.relative_to(root)) for p in (root/'src/fraud_scout').rglob('*.py')}|{'requirements/models.lock','uv.lock'}
        current|={str(p.relative_to(root)) for p in (root/'config/adapters').glob('*.json')}
        expected={p for p in tracked if p.endswith(('.py','.json')) or p in ('uv.lock','requirements/models.lock')}
        if current!=expected:raise ValueError('Declared implementation file set differs')
        for name in sorted(expected):
            original=subprocess.check_output(['git','show',commit+':'+name],cwd=root,stderr=subprocess.DEVNULL)
            if original!=(root/name).read_bytes():raise ValueError('Running implementation differs from declared commit')
        if digest(root/'uv.lock')!=config['dependency_lock_hash']:raise ValueError('Dependency lock identity differs')
        locked={p['name']:p['version'] for p in tomllib.loads((root/'uv.lock').read_text())['package'] if 'version' in p}
        for package in ('duckdb','pyarrow','pydantic','psutil'):
            if version(package)!=locked[package]:raise ValueError('Runtime differs from dependency lock')
        _model_lock()
    except (subprocess.CalledProcessError,OSError,KeyError) as exc:raise ValueError('Declared implementation cannot be verified') from exc
