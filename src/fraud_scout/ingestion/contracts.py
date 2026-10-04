"""Explicit source and adapter contracts shared by import and transfer."""
from contextlib import ExitStack, contextmanager
from datetime import date
import hashlib
import os
from pathlib import Path, PurePosixPath
import stat
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

Positive = Annotated[StrictInt, Field(gt=0)]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
SOURCE_HOSTS = frozenset({"stopendataprod.blob.core.windows.net"})


def validate_source_url(value: str, hosts=SOURCE_HOSTS) -> str:
    """Allow exact HTTPS host matches; never accept credentials or URL normalization tricks."""
    try:
        if any(char.isspace() or ord(char)<32 or ord(char)==127 for char in value):
            raise ValueError
        parsed = urlsplit(value)
        if (parsed.scheme != "https" or parsed.hostname not in hosts or parsed.username is not None
                or parsed.password is not None or parsed.port not in (None,443) or parsed.fragment):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("Source URL must use HTTPS and an explicitly allowlisted host") from None
    return value


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    key: Literal["hcpcs", "ndc", "enrollment", "revoked"]
    release: str
    name: str
    format: Literal["parquet"] = "parquet"
    url: str
    checksum: Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
    size: Positive | None
    local_path: str
    scope: dict[str, object] = Field(default_factory=dict)
    source_dates: dict[str, str] = Field(default_factory=dict)
    mapping_version: Literal["1"] = "1"
    etag: str | None = None
    max_bytes: Positive | None = None
    timeout_seconds: Annotated[Positive, Field(le=3600)] = 60
    title: str | None = None
    catalog_url: str | None = None
    status: str | None = None
    observed_sha256: str | None = None
    verified_at_utc: str | None = None

    @field_validator("release")
    @classmethod
    def iso_date(cls, value):
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("Release must be an ISO date")
        return value

    @field_validator("local_path", "name")
    @classmethod
    def relative_path(cls, value):
        parts = PurePosixPath(value)
        if (not value or not parts.parts or parts.is_absolute() or ".." in parts.parts or ":" in value
                or "\\" in value or any(ord(char)<32 for char in value)):
            raise ValueError("Source path must stay inside its root")
        return value

    @property
    def sha256(self):
        return self.checksum[7:]


class Column(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: str
    logical: str


class Adapter(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    contract_version: Annotated[StrictInt, Field(ge=1,le=1)]
    mapping_version: Literal["1"]
    schema_version: Literal["1"]
    key: str
    dataset_id: str
    program: str
    catalog_url: str
    pinned_release: str
    pinned_artifact_sha256: Hash
    required_columns: dict[str, Column]
    allowed_additive_columns: dict[str, str]
    additive_policy: Literal["only_reviewed_additions_are_ignored"]
    source_dates: dict[str, str]


@contextmanager
def open_raw(root: Path, relative: str):
    """Read through pinned directory descriptors, rejecting every symlink below root."""
    if not isinstance(root, Path) or not root.is_absolute() or root.is_symlink():
        raise ValueError("Raw root must be an absolute nonsymlink directory")
    anchor = root.resolve(strict=True)
    with ExitStack() as stack:
        parent = os.open(anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, parent)
        parts = PurePosixPath(relative).parts
        for part in parts[:-1]:
            parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, parent)
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        stream = stack.enter_context(os.fdopen(fd, "rb"))
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Raw source must be a regular file")
        yield stream, anchor / relative


def file_hash(stream) -> tuple[str, int]:
    stream.seek(0)
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(1024**2):
        digest.update(chunk)
        size += len(chunk)
    stream.seek(0)
    return digest.hexdigest(), size
