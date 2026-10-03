from pathlib import Path
import hashlib
import pytest
from fiscal_sentry.storage.artifacts import commit_artifact,verify_artifact
from fiscal_sentry.storage.mounts import read_mounts,artifact_path
from fiscal_sentry.contracts.errors import IntegrityFailure

def test_read_mount_cannot_publish_or_escape_and_resets(tmp_path):
    a=tmp_path/'original';b=tmp_path/'copy';a.mkdir();b.mkdir()
    source=tmp_path/'data';source.write_bytes(b'fixture')
    digest=hashlib.sha256(source.read_bytes()).hexdigest()
    original=commit_artifact(source,a,digest);copied=commit_artifact(source,b,digest)
    with read_mounts({str(a):str(b)}):
        assert artifact_path(original)==artifact_path(copied) and verify_artifact(original)
        with pytest.raises(ValueError):commit_artifact(source,a,digest)
        with pytest.raises(IntegrityFailure):artifact_path(original|{'uri':'file:///etc/passwd'})
    assert artifact_path(original)!=artifact_path(copied)
    with pytest.raises(ValueError):
        with read_mounts({str(a):str(tmp_path/'missing')}):pass
