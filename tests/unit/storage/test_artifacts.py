from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path

import pytest

from fiscal_sentry.contracts.errors import IntegrityFailure
from fiscal_sentry.storage.artifacts import commit_artifact, verify_artifact


@pytest.fixture
def files(tmp_path):
    root = tmp_path / "published"
    root.mkdir()
    staged = tmp_path / "closed.bin"
    staged.write_bytes(b"synthetic evidence\n")
    return staged, root, hashlib.sha256(b"synthetic evidence\n").hexdigest()


def object_path(manifest):
    from urllib.parse import unquote, urlsplit
    return Path(unquote(urlsplit(manifest["uri"]).path))


def test_artifact_hash_mismatch_preserves_prior_object(files):
    staged, root, digest = files
    original = commit_artifact(staged, root, digest)
    staged.write_bytes(b"changed")
    with pytest.raises(ValueError):
        commit_artifact(staged, root, digest)
    assert object_path(original).read_bytes() == b"synthetic evidence\n"
    assert verify_artifact(original)
    assert not list(root.rglob(".pending-*"))


def test_repeated_execution(files):
    staged, root, digest = files
    first = commit_artifact(staged, root, digest)
    assert commit_artifact(staged, root, digest) == first
    assert first["bytes"] == 19
    assert first["sha256"] == digest
    assert first["state"] == "complete"
    assert object_path(first).stat().st_mode & 0o222 == 0
    assert verify_artifact(first)


def test_changed_input_version(files):
    staged, root, digest = files
    original = commit_artifact(staged, root, digest)
    staged.write_bytes(b"new version")
    changed = commit_artifact(staged, root, hashlib.sha256(b"new version").hexdigest())
    assert original["uri"] != changed["uri"]
    assert verify_artifact(original) and verify_artifact(changed)
    assert object_path(original).read_bytes() == b"synthetic evidence\n"


def test_corrupt_existing_object_is_not_overwritten(files):
    staged, root, digest = files
    manifest = commit_artifact(staged, root, digest)
    stored = object_path(manifest)
    stored.chmod(0o600)
    stored.write_bytes(b"corrupt object")
    with pytest.raises(IntegrityFailure):
        commit_artifact(staged, root, digest)
    assert stored.read_bytes() == b"corrupt object"
    assert verify_artifact(manifest) is False
    assert not list(root.rglob(".pending-*"))


@pytest.mark.parametrize("bad", ["../escape", "A" * 64, "a" * 63, "", None])
def test_invalid_hash_cannot_escape_root(files, bad):
    staged, root, _ = files
    with pytest.raises(ValueError):
        commit_artifact(staged, root, bad)
    assert list(root.iterdir()) == []


def test_symlink_namespace_cannot_escape_root(files, tmp_path):
    staged, root, digest = files
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "objects").symlink_to(outside, target_is_directory=True)
    with pytest.raises((OSError, ValueError)):
        commit_artifact(staged, root, digest)
    assert list(outside.iterdir()) == []


def test_source_symlink_or_directory_is_rejected(files, tmp_path):
    staged, root, digest = files
    link = tmp_path / "source-link"
    link.symlink_to(staged)
    for source in [link, tmp_path]:
        with pytest.raises((OSError, ValueError)):
            commit_artifact(source, root, digest)


def test_verify_rejects_path_escape_and_symlink_object(files, tmp_path):
    staged, root, digest = files
    manifest = commit_artifact(staged, root, digest)
    assert not verify_artifact(manifest | {"uri": staged.as_uri()})
    stored = object_path(manifest)
    stored.unlink()
    stored.symlink_to(staged)
    assert not verify_artifact(manifest)
    with pytest.raises(IntegrityFailure):
        commit_artifact(staged, root, digest)


@pytest.mark.parametrize("change", [{"bytes": 99}, {"bytes": True}, {"state": "building"},
    {"contract_version": 2}, {"uri": "https://example.test/a"}, {"sha256": "bad"}, {"extra": "x"}])
def test_invalid_manifest_does_not_verify(files, change):
    manifest = commit_artifact(*files)
    assert verify_artifact(manifest | change) is False


def test_partial_failure_is_visible(files, monkeypatch):
    staged, root, digest = files
    def unavailable(*args, **kwargs):
        raise OSError("publication unavailable")
    monkeypatch.setattr("fiscal_sentry.storage.artifacts.os.link", unavailable)
    with pytest.raises(OSError, match="unavailable"):
        commit_artifact(staged, root, digest)
    assert not list(root.rglob(".pending-*"))
    assert not list(root.rglob(digest))


def test_concurrent_matching_publication(files):
    with ThreadPoolExecutor(max_workers=4) as pool:
        manifests = list(pool.map(lambda _: commit_artifact(*files), range(4)))
    assert all(item == manifests[0] for item in manifests)
    assert verify_artifact(manifests[0])
    assert not list(files[1].rglob(".pending-*"))


def test_large_file_uses_bounded_reads_and_isolated_copy(files, monkeypatch):
    staged, root, _ = files
    content = b"0123456789" * 300000
    staged.write_bytes(content)
    real_read = os.read
    def bounded_read(fd, count):
        assert 0 < count <= 1024**2
        return real_read(fd, count)
    monkeypatch.setattr("fiscal_sentry.storage.artifacts.os.read", bounded_read)
    manifest = commit_artifact(staged, root, hashlib.sha256(content).hexdigest())
    staged.write_bytes(b"mutated source")
    assert verify_artifact(manifest)
    assert manifest["bytes"] == 3000000
    assert object_path(manifest).read_bytes() == content


def test_missing_object_does_not_verify(files):
    manifest = commit_artifact(*files)
    object_path(manifest).unlink()
    assert verify_artifact(manifest) is False
