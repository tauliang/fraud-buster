"""POSIX local attempt ownership; expiry never permits concurrent writers."""
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import json
import os
from pathlib import Path

from fiscal_sentry.contracts.errors import IdempotencyConflict, StaleVersion
from fiscal_sentry.contracts.identity import canonical_json
from fiscal_sentry.features.contracts import RunContext


def root_for(context):
    run=RunContext.model_validate(context)
    return Path(run.build_root)/run.run_id/str(run.attempt)


@dataclass
class BuildOwner:
    root: Path
    identity: dict

    def assert_current(self):
        try:
            marker=self.root/'owner.json'
            if marker.is_symlink() or json.loads(marker.read_text())!=self.identity:
                raise StaleVersion('Build ownership changed')
        except (OSError,ValueError) as exc:
            raise StaleVersion('Build ownership is unavailable') from exc


def assert_attempt_owner(context):
    """Standalone pure builds have no marker; orchestrated builds always do."""
    run=RunContext.model_validate(context)
    marker=Path(run.build_root)/'owner.json'
    if run.owned_attempt:
        try:
            body=json.loads(marker.read_text())
            if marker.is_symlink() or body.get('owner_token')!=run.owner_token or body.get('fingerprint')!=run.fingerprint or body.get('run_id')!=run.run_id or body.get('attempt')!=run.attempt:
                raise StaleVersion('Build ownership changed before publication')
        except (OSError,ValueError) as exc:
            raise StaleVersion('Build ownership is unavailable before publication') from exc



@contextmanager
def claim_build(context,*,input_hash=None):
    run=RunContext.model_validate(context)
    admission=os.open(Path(run.build_root)/'analytics.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try:
            fcntl.flock(admission,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise IdempotencyConflict('The initial pilot already has an active analytical build') from exc
        with _claim_attempt(run.model_dump(),input_hash=input_hash) as owner:
            yield owner
    finally:
        os.close(admission)


@contextmanager
def _claim_attempt(context,*,input_hash=None):
    run=RunContext.model_validate(context)
    root=root_for(context)
    for path in (root.parent,root):
        path.mkdir(mode=0o700,exist_ok=True)
        if path.is_symlink() or not path.is_dir():
            raise ValueError('Build attempt paths must be private directories')
    fd=os.open(root/'writer.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise IdempotencyConflict('A writer already owns this attempt') from exc
        identity={'contract_version':1,'run_id':run.run_id,'attempt':run.attempt,
            'fingerprint':run.fingerprint,'owner_token':run.owner_token,'input_hash':input_hash}
        marker=root/'owner.json'
        try:
            marker_fd=os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        except FileExistsError:
            if marker.is_symlink() or json.loads(marker.read_text())!=identity:
                raise IdempotencyConflict('Attempt identity or ownership conflicts')
        else:
            with os.fdopen(marker_fd,'wb') as stream:
                stream.write(canonical_json(identity))
                stream.flush()
                os.fsync(stream.fileno())
        owner=BuildOwner(root,identity)
        owner.assert_current()
        yield owner
    finally:
        os.close(fd)


def write_receipt(owner,payload):
    owner.assert_current()
    target=owner.root/'execution.json'
    temporary=owner.root/'execution.pending'
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(canonical_json(payload))
            stream.flush()
            os.fsync(stream.fileno())
        owner.assert_current()
        os.replace(temporary,target)
    finally:
        temporary.unlink(missing_ok=True)
