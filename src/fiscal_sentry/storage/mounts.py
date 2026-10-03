"""Trusted operator-only read mounts; logical evidence identities stay frozen."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from fiscal_sentry.contracts.errors import IntegrityFailure

_mounts = ContextVar('artifact_read_mounts', default={})

def resolve_root(root):
    return Path(_mounts.get().get(str(root), str(root)))

@contextmanager
def read_mounts(mapping):
    checked={}
    for logical,physical in mapping.items():
        a,b=Path(logical),Path(physical)
        if not a.is_absolute() or not b.is_absolute() or b.is_symlink() or not b.is_dir() or b.resolve()!=b:
            raise ValueError('Restore mounts require absolute canonical directories')
        checked[str(a)]=str(b)
    token=_mounts.set(checked)
    try: yield
    finally: _mounts.reset(token)

def artifact_path(manifest):
    root=Path(manifest['root']); digest=manifest['sha256']
    expected=root/'objects'/'sha256'/digest[:2]/digest
    if manifest['uri']!=expected.as_uri():
        raise IntegrityFailure('Artifact URI does not match its pinned root')
    return resolve_root(root)/'objects'/'sha256'/digest[:2]/digest

def require_writable(root):
    if str(root) in _mounts.get():
        raise ValueError('Restored evidence mounts are read-only')
