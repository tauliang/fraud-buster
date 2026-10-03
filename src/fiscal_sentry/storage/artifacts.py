"""Local POSIX artifact storage with bounded IO and atomic no-clobber links."""
from contextlib import ExitStack, contextmanager
import hashlib
import os
from pathlib import Path
import re
import stat
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.storage.mounts import resolve_root, require_writable

_HASH = re.compile(r"[0-9a-f]{64}\Z")
_CHUNK = 1024**2
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


class ArtifactManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    contract_version: Annotated[StrictInt, Field(ge=1, le=1)]
    root: str
    uri: str
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    bytes: Annotated[StrictInt, Field(ge=0)]
    state: Literal["complete"]


@contextmanager
def _root_directory(root: Path):
    if not isinstance(root, Path) or not root.is_absolute() or root.is_symlink():
        raise ValueError("Artifact root must be an absolute nonsymlink directory")
    resolved = root.resolve(strict=True)
    fd = os.open(resolved, _DIR_FLAGS)
    try:
        yield resolved, fd
    finally:
        os.close(fd)


@contextmanager
def _object_directory(root_fd: int, digest: str, create: bool):
    with ExitStack() as stack:
        parent = root_fd
        for name in ("objects", "sha256", digest[:2]):
            if create:
                try:
                    os.mkdir(name, mode=0o755, dir_fd=parent)
                    os.fsync(parent)
                except FileExistsError:
                    pass
            child = os.open(name, _DIR_FLAGS, dir_fd=parent)
            stack.callback(os.close, child)
            parent = child
        yield parent


def _stream(fd: int, target: int | None = None) -> tuple[str, int]:
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        raise ValueError("Artifacts must be regular files")
    digest = hashlib.sha256()
    size = 0
    while chunk := os.read(fd, _CHUNK):
        digest.update(chunk)
        size += len(chunk)
        if target is not None:
            remaining = memoryview(chunk)
            while remaining:
                written = os.write(target, remaining)
                if written == 0:
                    raise OSError("Artifact write made no progress")
                remaining = remaining[written:]
    return digest.hexdigest(), size


def _matches(directory: int, digest: str, size: int) -> bool:
    try:
        fd = os.open(digest, _FILE_FLAGS, dir_fd=directory)
        try:
            return _stream(fd) == (digest, size)
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return False


def commit_artifact(staged_path: Path, root: Path, expected_hash: str) -> dict[str, object]:
    """Copy a closed file, verify and publish without modifying any prior object.

    The caller owns and closes the source. A private copy inside the artifact
    root makes publication atomic even when source scratch is on another
    filesystem. Descriptor-relative operations reject symlink descendants.
    Hash mismatch is ValueError; corrupt existing objects are IntegrityFailure.
    IO failures propagate and never return a completed manifest.
    """
    require_writable(root)
    if not isinstance(expected_hash, str) or not _HASH.fullmatch(expected_hash):
        raise ValueError("Expected SHA-256 must be 64 lowercase hexadecimal characters")
    if not isinstance(staged_path, Path) or not staged_path.is_absolute():
        raise ValueError("Staging file must be an absolute path")
    with _root_directory(root) as (anchor, root_fd), _object_directory(root_fd, expected_hash, True) as directory:
        pending = ".pending-" + uuid4().hex
        target = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
        try:
            with ExitStack() as stack:
                stack.callback(os.close, target)
                source = os.open(staged_path, _FILE_FLAGS)
                stack.callback(os.close, source)
                digest, size = _stream(source, target)
                if digest != expected_hash:
                    raise ValueError("Staged artifact does not match expected SHA-256")
                os.fchmod(target, 0o444)
                os.fsync(target)
            try:
                os.link(pending, expected_hash, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
            except FileExistsError:
                if not _matches(directory, expected_hash, size):
                    raise IntegrityFailure("Existing content-addressed object failed verification") from None
            os.fsync(directory)
            return {"contract_version": 1, "root": str(anchor),
                    "uri": (anchor / "objects" / "sha256" / expected_hash[:2] / expected_hash).as_uri(),
                    "sha256": digest, "bytes": size, "state": "complete"}
        finally:
            os.unlink(pending, dir_fd=directory)
            os.fsync(directory)


def verify_artifact(manifest: dict[str, object]) -> bool:
    """Verify a trusted pinned manifest; return false for unavailable/corrupt data.

    Its root is caller-supplied context, not an authorization grant. Reads must
    use trusted catalog manifests; later service layers enforce authorization.
    """
    try:
        model = ArtifactManifest.model_validate(manifest)
        with _root_directory(resolve_root(model.root)) as (anchor, root_fd):
            expected = Path(model.root) / "objects" / "sha256" / model.sha256[:2] / model.sha256
            if model.uri != expected.as_uri():
                return False
            with _object_directory(root_fd, model.sha256, False) as directory:
                return _matches(directory, model.sha256, model.bytes)
    except (OSError, ValueError):
        return False
