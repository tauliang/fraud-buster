"""Bounded HTTPS transfer with durable attempts and validated range recovery."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import random
import re
import queue
import socket
import stat
import threading
import time
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

from fiscal_sentry.contracts.identity import canonical_id, canonical_json
from fiscal_sentry.ingestion.contracts import SOURCE_HOSTS, Source, file_hash, validate_source_url

_CHUNK = 1024**2


class _Response:
    def __init__(self, response, connection, sock):
        self.response, self.connection, self.sock = response, connection, sock
        self.status, self.headers = response.status, response.headers

    def read(self, count):
        return self.response.read1(count)

    def set_timeout(self, seconds):
        # HTTPResponse may close the socket as soon as Content-Length is satisfied.
        if not self.response.isclosed():
            self.sock.settimeout(seconds)

    def close(self):
        self.response.close()
        self.connection.close()


def https_transport(url, headers, timeout):
    """Bound connection and header receipt by a total deadline; never redirect."""
    parsed = urlsplit(url)
    connection = http.client.HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=timeout)
    deadline = time.monotonic() + timeout
    results = queue.Queue(maxsize=1)
    cancelled = threading.Event()
    publication = threading.Lock()

    def receive():
        result = None
        try:
            connection.connect()
            # A resolver already running cannot be interrupted. Never issue a
            # request if it finishes after the caller has cancelled this attempt.
            if cancelled.is_set():
                return
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            connection.request("GET", path, headers=headers)
            sock = connection.sock
            result = _Response(connection.getresponse(), connection, sock)
        except BaseException as error:
            result = error
        finally:
            with publication:
                if cancelled.is_set():
                    if isinstance(result, _Response):
                        result.close()
                    connection.close()
                else:
                    if isinstance(result, BaseException):
                        connection.close()
                    results.put(result)

    threading.Thread(target=receive, daemon=True).start()
    try:
        result = results.get(timeout=max(0, deadline - time.monotonic()))
    except queue.Empty:
        with publication:
            cancelled.set()
            # shutdown also interrupts HTTPResponse's buffered socket reader.
            if connection.sock is not None:
                try:
                    connection.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            connection.close()
            try:
                late = results.get_nowait()
            except queue.Empty:
                late = None
            if isinstance(late, _Response):
                late.close()
        raise TimeoutError("Source connection and headers exceeded the attempt deadline") from None
    if isinstance(result, BaseException):
        raise result
    return result


class _Store:
    def __init__(self, path, fd):
        self.path, self.fd = path, fd

    @contextmanager
    def file(self, name, mode="rb"):
        flags = os.O_RDONLY if mode == "rb" else os.O_WRONLY | os.O_CREAT | (os.O_APPEND if mode == "ab" else os.O_TRUNC)
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=self.fd)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise ValueError("Transfer files must be regular files")
        except BaseException:
            os.close(fd)
            raise
        with os.fdopen(fd, mode) as stream:
            try:
                yield stream
            finally:
                if mode != "rb":
                    stream.flush()
                    os.fsync(stream.fileno())

    def state(self, value=None):
        if value is None:
            try:
                with self.file("state.json") as stream:
                    return json.load(stream)
            except FileNotFoundError:
                return {"attempts": 0, "etag": None, "result": None}
        pending = ".state-" + uuid4().hex
        try:
            with self.file(pending, "wb") as stream:
                stream.write(canonical_json(value))
            os.replace(pending, "state.json", src_dir_fd=self.fd, dst_dir_fd=self.fd)
            os.fsync(self.fd)
        finally:
            try:
                os.unlink(pending, dir_fd=self.fd)
            except FileNotFoundError:
                pass

    def event(self, value):
        with self.file("attempts.jsonl", "ab") as stream:
            stream.write(canonical_json(value) + b"\n")

    def partial_size(self):
        try:
            item = os.stat("source.part", dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return 0
        if not stat.S_ISREG(item.st_mode):
            raise ValueError("Partial staging must be a regular file")
        return item.st_size

    def restart(self, state):
        if self.partial_size():
            os.rename("source.part", "rejected-" + uuid4().hex + ".part", src_dir_fd=self.fd, dst_dir_fd=self.fd)
            os.fsync(self.fd)
        state["etag"] = None
        self.state(state)


@contextmanager
def _workspace(build, fingerprint):
    if not isinstance(build, Path) or not build.is_absolute() or build.is_symlink():
        raise ValueError("Build root must be an absolute nonsymlink directory")
    anchor = build.resolve(strict=True)
    with ExitStack() as stack:
        parent = os.open(anchor, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        stack.callback(os.close, parent)
        for name in ("transfers", fingerprint):
            try:
                os.mkdir(name, mode=0o700, dir_fd=parent)
                os.fsync(parent)
            except FileExistsError:
                pass
            parent = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            stack.callback(os.close, parent)
        store = _Store(anchor / "transfers" / fingerprint, parent)
        with store.file("lock", "ab") as lock:
            # One writer per identity; lock acquisition never blocks a caller indefinitely.
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield store


class _TransferError(Exception):
    def __init__(self, code, transient=False, retry_after=None):
        self.code, self.transient, self.retry_after = code, transient, retry_after


def _strong_etag(value):
    return isinstance(value, str) and len(value)>=2 and value.startswith('"') and value.endswith('"')


def _delay(attempt, retry_after, jitter):
    base = min(60, 2**attempt * (1 + jitter()))
    if retry_after:
        try:
            base = max(base, float(retry_after))
        except ValueError:
            try:
                base = max(base, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass
    return max(0, min(60, base))


def _transfer(spec, store, state, hosts, transport, ceiling):
    offset = store.partial_size()
    if offset and not _strong_etag(state.get("etag")):
        store.restart(state)
        offset = 0
    headers = {"Accept-Encoding": "identity"}
    if offset:
        headers.update(Range=f"bytes={offset}-", **{"If-Range": state["etag"]})
    deadline = time.monotonic() + spec.timeout_seconds
    url = spec.url
    response = None
    try:
        for redirects in range(6):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _TransferError("timeout", True)
            try:
                response = transport(url, headers, remaining)
            except (OSError, http.client.HTTPException):
                raise _TransferError("transient_network", True) from None
            if response.status not in (301,302,303,307,308):
                break
            location = response.headers.get("Location")
            response.close()
            response = None
            if not location or redirects == 5:
                raise _TransferError("redirect_limit")
            try:
                url = validate_source_url(urljoin(url, location), hosts)
            except ValueError:
                raise _TransferError("unallowlisted_redirect") from None
        status = response.status
        if status == 429 or 500 <= status < 600:
            raise _TransferError("transient_http", True, response.headers.get("Retry-After"))
        if status >= 400:
            raise _TransferError("permanent_http")
        if status not in (200,206):
            raise _TransferError("unexpected_http")
        etag = response.headers.get("ETag")
        if spec.etag is not None and etag != spec.etag:
            raise _TransferError("remote_identity_changed")
        if response.headers.get("Content-Encoding", "identity").lower() != "identity":
            raise _TransferError("unsupported_encoding")
        if status == 206:
            matched = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)", response.headers.get("Content-Range", ""))
            if not matched:
                store.restart(state)
                raise _TransferError("invalid_range", True)
            start, end, total = map(int, matched.groups())
            if (not offset or etag != state.get("etag") or start != offset or end < start
                    or end >= total or total > ceiling or (spec.size is not None and total != spec.size)):
                store.restart(state)
                raise _TransferError("invalid_range", True)
            expected_body = end - start + 1
        else:
            if offset:
                store.restart(state)
            offset = 0
            expected_body = None
        content_length = response.headers.get("Content-Length")
        if content_length is not None:
            try:
                length = int(content_length)
            except ValueError:
                raise _TransferError("invalid_length") from None
            if length < 0 or offset + length > ceiling:
                raise _TransferError("size_limit")
            if expected_body is not None and length != expected_body:
                store.restart(state)
                raise _TransferError("invalid_range", True)
            expected_body = length
        state["etag"] = etag if _strong_etag(etag) else None
        store.state(state)
        observed_body = 0
        with store.file("source.part", "ab" if offset else "wb") as stream:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise _TransferError("timeout", True)
                try:
                    if hasattr(response, "set_timeout"):
                        response.set_timeout(remaining)
                    reader = getattr(response, "read1", response.read)
                    chunk = reader(min(_CHUNK, ceiling - offset - observed_body + 1))
                except (OSError, http.client.HTTPException):
                    raise _TransferError("transient_network", True) from None
                if time.monotonic() >= deadline:
                    raise _TransferError("timeout", True)
                if not chunk:
                    break
                if offset + observed_body + len(chunk) > ceiling:
                    raise _TransferError("size_limit")
                stream.write(chunk)
                observed_body += len(chunk)
        if expected_body is not None and observed_body != expected_body:
            raise _TransferError("short_read", True)
        with store.file("source.part") as stream:
            digest, size = file_hash(stream)
        if spec.size is not None and size < spec.size:
            raise _TransferError("short_read", True)
        if digest != spec.sha256 or (spec.size is not None and size != spec.size):
            raise _TransferError("integrity_failed")
        name = spec.sha256 + ".parquet"
        try:
            os.link("source.part", name, src_dir_fd=store.fd, dst_dir_fd=store.fd, follow_symlinks=False)
        except FileExistsError:
            with store.file(name) as stream:
                if file_hash(stream) != (digest,size):
                    raise _TransferError("integrity_failed") from None
        os.unlink("source.part", dir_fd=store.fd)
        os.fsync(store.fd)
        return {"staged_path": str(store.path / name), "observed_sha256": digest, "observed_bytes": size}
    finally:
        if response is not None:
            response.close()


def fetch_source(source: dict[str, object], settings: dict[str, object]) -> dict[str, object]:
    """Return verified closed staging or a persisted safe failure; never register partial data.

    Five total attempts belong to one pinned transfer fingerprint across process
    resumes. A terminal failure is retained; changed source/configuration gets
    a new workspace. Injected transports are test/application dependencies,
    never an option in an untrusted source manifest.
    """
    spec = Source.model_validate(source)
    hosts = frozenset(settings.get("source_hosts", SOURCE_HOSTS))
    validate_source_url(spec.url, hosts)
    ceiling = spec.max_bytes or spec.size
    if ceiling is None or (spec.size is not None and spec.size > ceiling):
        raise ValueError("Transfer requires a size ceiling covering its pinned expected size")
    if spec.etag is not None and not _strong_etag(spec.etag):
        raise ValueError("Pinned ETag must be a strong quoted identity")
    fingerprint = canonical_id("source_transfer", {"source": spec.model_dump(), "allowed_hosts": sorted(hosts), "transfer_contract": 1})
    transport = settings.get("transport", https_transport)
    sleep, jitter = settings.get("sleep", time.sleep), settings.get("jitter", random.random)
    with _workspace(settings["build_root"], fingerprint) as store:
        state = store.state()
        def result(kind, **fields):
            return {"state": kind, "fingerprint": fingerprint, "attempts": state["attempts"],
                    "state_path": str(store.path / "state.json")} | fields
        def persist(value):
            state["result"] = value
            store.state(state)
            return value
        cached = state.get("result")
        if cached is None:
            # Recover a closed object/complete partial when the completion acknowledgement was lost.
            name = spec.sha256 + ".parquet"
            for candidate in (name, "source.part"):
                try:
                    with store.file(candidate) as stream:
                        if candidate == "source.part" and spec.size is not None and os.fstat(stream.fileno()).st_size < spec.size:
                            continue
                        digest, size = file_hash(stream)
                except FileNotFoundError:
                    continue
                if digest != spec.sha256 or size > ceiling or (spec.size is not None and size != spec.size):
                    if candidate == "source.part":
                        continue
                    return persist(result("failed", error_code="integrity_failed"))
                if candidate == "source.part":
                    os.link(candidate, name, src_dir_fd=store.fd, dst_dir_fd=store.fd, follow_symlinks=False)
                    os.unlink(candidate, dir_fd=store.fd)
                    os.fsync(store.fd)
                store.event({"attempt": state["attempts"], "event": "recovered", "outcome": "verified"})
                state["retryable"] = False
                return persist(result("verified", staged_path=str(store.path / name), observed_sha256=digest, observed_bytes=size))
        if cached and cached["state"] == "verified":
            path = Path(cached["staged_path"])
            try:
                if path.parent != store.path:
                    raise ValueError("Invalid staged location")
                with store.file(path.name) as stream:
                    if file_hash(stream) != (spec.sha256,cached["observed_bytes"]):
                        raise ValueError("Staged verification failed")
            except (OSError, ValueError):
                return persist(result("failed", error_code="integrity_failed"))
            return cached
        if cached and not state.get("retryable", False):
            return cached
        while state["attempts"] < 5:
            state["attempts"] += 1
            state["result"] = None
            store.state(state)
            store.event({"attempt": state["attempts"], "event": "started"})
            try:
                output = _transfer(spec, store, state, hosts, transport, ceiling)
            except _TransferError as error:
                failure = error
            else:
                store.event({"attempt": state["attempts"], "event": "finished", "outcome": "verified"})
                state["retryable"] = False
                return persist(result("verified", **output))
            retry = failure.transient and state["attempts"] < 5
            code = failure.code if not failure.transient or retry else "retry_exhausted"
            store.event({"attempt": state["attempts"], "event": "finished", "outcome": code})
            state["retryable"] = retry
            failed = persist(result("failed", error_code=code))
            if not retry:
                return failed
            sleep(_delay(state["attempts"], failure.retry_after, jitter))
        return persist(result("failed", error_code="retry_exhausted"))
