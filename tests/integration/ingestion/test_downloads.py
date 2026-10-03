import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import socket
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import urlsplit

import pytest

from fiscal_sentry.ingestion.downloads import fetch_source

BODY = b"synthetic transfer bytes"
HOST = "stopendataprod.blob.core.windows.net"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@pytest.fixture
def server_factory(tmp_path):
    servers = []
    def make(plans):
        requests = []
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append({"path": self.path, "range": self.headers.get("Range"), "if_range": self.headers.get("If-Range")})
                plan = plans.pop(0) if plans else {"body": BODY}
                body = plan.get("body", b"")
                if plan.get("slow_headers"):
                    try:
                        self.wfile.write(b"HTTP/1.1 200 OK\r\n")
                        self.wfile.flush()
                        for number in range(6):
                            time.sleep(0.3)
                            self.wfile.write(f"X-Slow-{number}: fixture\r\n".encode())
                            self.wfile.flush()
                        self.wfile.write(f"Content-Length: {len(body)}\r\nETag: \"v1\"\r\n\r\n".encode()+body)
                        self.wfile.flush()
                    except (BrokenPipeError,ConnectionResetError):
                        pass
                    self.close_connection = True
                    return
                self.send_response(plan.get("status", 200))
                headers = {"Content-Length": str(len(body)), "ETag": '"v1"'} | plan.get("headers", {})
                for key, value in headers.items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)
                self.wfile.flush()
                self.close_connection = True
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append((server, thread))
        opener = build_opener(NoRedirect())
        def transport(url, headers, timeout):
            # Only transport is translated; production URL validation remains active.
            parsed = urlsplit(url)
            target = f"http://127.0.0.1:{server.server_port}" + parsed.path
            try:
                return opener.open(Request(target, headers=headers), timeout=timeout)
            except HTTPError as error:
                return error
        build = tmp_path / ("build-" + str(len(servers)))
        build.mkdir()
        sleeps = []
        settings = {"build_root": build, "transport": transport, "sleep": sleeps.append, "jitter": lambda: 0.0,
                    "test_server_port": server.server_port}
        source = {"key": "hcpcs", "release": "2020-01-01", "name": "fixture.parquet", "local_path": "fixture.parquet",
                  "url": f"https://{HOST}/fixtures/2020-01-01/fixture.parquet", "size": len(BODY),
                  "checksum": "sha256:" + hashlib.sha256(BODY).hexdigest(), "max_bytes": 1024, "timeout_seconds": 2}
        return source, settings, requests, sleeps
    yield make
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def truncated():
    return {"body": BODY[:7], "headers": {"Content-Length": str(len(BODY))}}


def test_ignored_range_never_appends_full_object(server_factory):
    source, settings, requests, _ = server_factory([truncated(), {"body": BODY}])
    result = fetch_source(source, settings)
    assert result["state"] == "verified"
    assert result["observed_bytes"] == len(BODY)
    assert result["observed_sha256"] == hashlib.sha256(BODY).hexdigest()
    assert Path(result["staged_path"]).read_bytes() == BODY
    assert requests[1]["range"] == "bytes=7-"
    assert requests[1]["if_range"] == '"v1"'


def test_valid_content_range_resumes_exactly(server_factory):
    source, settings, requests, _ = server_factory([truncated(), {"status": 206, "body": BODY[7:],
        "headers": {"Content-Range": f"bytes 7-{len(BODY)-1}/{len(BODY)}"}}])
    result = fetch_source(source, settings)
    assert result["state"] == "verified"
    assert Path(result["staged_path"]).read_bytes() == BODY
    assert len(requests) == 2


@pytest.mark.parametrize("headers", [
    {"ETag": '"changed"', "Content-Range": f"bytes 7-{len(BODY)-1}/{len(BODY)}"},
    {"Content-Range": f"bytes 0-{len(BODY)-1}/{len(BODY)}"},
    {"Content-Range": "bad"},
])
def test_changed_etag_or_bad_range_restarts_in_new_staging(server_factory, headers):
    source, settings, requests, _ = server_factory([truncated(), {"status": 206, "body": BODY[7:], "headers": headers}, {"body": BODY}])
    result = fetch_source(source, settings)
    assert result["state"] == "verified"
    assert requests[2]["range"] is None
    assert Path(result["staged_path"]).read_bytes() == BODY


def test_weak_etag_never_authorizes_resume(server_factory):
    first = truncated(); first["headers"]["ETag"] = 'W/"v1"'
    source, settings, requests, _ = server_factory([first, {"body": BODY}])
    assert fetch_source(source, settings)["state"] == "verified"
    assert requests[1]["range"] is None


def test_repeated_execution(server_factory):
    source, settings, requests, _ = server_factory([{"body": BODY}])
    first = fetch_source(source, settings)
    assert fetch_source(source, settings) == first
    assert len(requests) == 1
    record = json.loads(Path(first["state_path"]).read_text())
    assert record["result"]["state"] == "verified"
    events = [json.loads(line) for line in (Path(first["state_path"]).parent / "attempts.jsonl").read_text().splitlines()]
    assert events[-1]["outcome"] == "verified"


def test_changed_input_version(server_factory):
    source, settings, requests, _ = server_factory([{"body": BODY}, {"body": BODY}])
    original = fetch_source(source, settings)
    changed = fetch_source(source | {"timeout_seconds": 3}, settings)
    assert changed["fingerprint"] != original["fingerprint"]
    assert changed["staged_path"] != original["staged_path"]
    assert Path(original["staged_path"]).read_bytes() == BODY
    assert len(requests) == 2


def test_partial_failure_is_visible(server_factory):
    source, settings, requests, sleeps = server_factory([{"status": 503}] * 5)
    result = fetch_source(source, settings)
    assert result["state"] == "failed"
    assert result["error_code"] == "retry_exhausted"
    assert result["attempts"] == 5
    assert "staged_path" not in result
    assert json.loads(Path(result["state_path"]).read_text())["result"] == result
    assert len(requests) == 5
    assert sleeps == [2,4,8,16]


def test_retry_after_is_bounded_and_transient_errors_recover(server_factory):
    source, settings, requests, sleeps = server_factory([
        {"status": 429, "headers": {"Retry-After": "90"}}, {"status": 500}, {"body": BODY}])
    assert fetch_source(source, settings)["state"] == "verified"
    assert sleeps == [60,4]
    assert len(requests) == 3


@pytest.mark.parametrize("status", [400,401,403,404,410])
def test_permanent_http_failure_stops_and_is_durable(server_factory, status):
    source, settings, requests, sleeps = server_factory([{"status": status}])
    first = fetch_source(source, settings)
    assert first["error_code"] == "permanent_http"
    assert first["state"] == "failed"
    assert fetch_source(source, settings) == first
    assert len(requests) == 1
    assert sleeps == []


def test_redirect_is_validated_before_second_request(server_factory):
    source, settings, requests, _ = server_factory([{"status": 302, "headers": {"Location": "https://evil.example/object"}}])
    result = fetch_source(source, settings)
    assert result["error_code"] == "unallowlisted_redirect"
    assert len(requests) == 1


def test_allowlisted_relative_redirect_can_succeed(server_factory):
    source, settings, requests, _ = server_factory([{"status": 302, "headers": {"Location": "/fixtures/pinned"}}, {"body": BODY}])
    assert fetch_source(source, settings)["state"] == "verified"
    assert requests[1]["path"] == "/fixtures/pinned"


@pytest.mark.parametrize("change", [{"url": "http://stopendataprod.blob.core.windows.net/a"},
    {"url": "https://untrusted.example/a"}, {"max_bytes": 1}, {"timeout_seconds": 0}, {"max_bytes": -1}])
def test_invalid_source_never_calls_transport(server_factory, change):
    source, settings, requests, _ = server_factory([])
    with pytest.raises(ValueError):
        fetch_source(source | change, settings)
    assert requests == []


def test_size_ceiling_and_hash_failure_never_publish(server_factory):
    source, settings, requests, _ = server_factory([{"body": BODY * 100}])
    result = fetch_source(source | {"max_bytes": 100}, settings)
    assert result["state"] == "failed"
    assert result["error_code"] == "size_limit"
    assert "staged_path" not in result
    source, settings, _, _ = server_factory([{"body": b"x" * len(BODY)}])
    result = fetch_source(source, settings)
    assert result["error_code"] == "integrity_failed"


def test_verified_staging_corruption_cannot_be_reused(server_factory):
    source, settings, requests, _ = server_factory([{"body": BODY}])
    first = fetch_source(source, settings)
    Path(first["staged_path"]).write_bytes(b"corrupt")
    second = fetch_source(source, settings)
    assert second["state"] == "failed"
    assert second["error_code"] == "integrity_failed"
    assert len(requests) == 1


def test_pinned_etag_cannot_silently_change(server_factory):
    source, settings, requests, _ = server_factory([{"body": BODY, "headers": {"ETag": '"v2"'}}])
    result = fetch_source(source | {"etag": '"v1"'}, settings)
    assert result["error_code"] == "remote_identity_changed"
    assert len(requests) == 1


def test_connection_failures_stop_after_five_attempts(server_factory):
    source, settings, _, sleeps = server_factory([])
    def unavailable(*args):
        raise TimeoutError("network unavailable")
    settings["transport"] = unavailable
    result = fetch_source(source, settings)
    assert result["error_code"] == "retry_exhausted"
    assert result["attempts"] == 5
    assert sleeps == [2,4,8,16]


def test_transient_dns_failure_is_recorded_and_retried(server_factory):
    source, settings, _, sleeps = server_factory([])
    def unavailable(*args):
        raise socket.gaierror(socket.EAI_AGAIN, "temporary resolution failure")
    settings["transport"] = unavailable
    result = fetch_source(source, settings)
    assert result["state"] == "failed"
    assert result["error_code"] == "retry_exhausted"
    assert result["attempts"] == 5
    assert sleeps == [2,4,8,16]


def test_default_transport_uses_bounded_socket_reads_and_preserves_query(server_factory, monkeypatch):
    source, settings, requests, _ = server_factory([truncated(), {"body": BODY}])
    port = settings["test_server_port"]
    monkeypatch.setattr("fiscal_sentry.ingestion.downloads.http.client.HTTPSConnection",
        lambda host, port_arg, timeout: http.client.HTTPConnection("127.0.0.1", port, timeout=timeout))
    del settings["transport"]
    result = fetch_source(source | {"url": source["url"] + "?fixture=1"}, settings)
    assert result["state"] == "verified"
    assert Path(result["staged_path"]).read_bytes() == BODY
    assert requests[0]["path"].endswith("?fixture=1")
    assert requests[1]["range"] == "bytes=7-"


def test_partial_network_failure_fsyncs_staging_before_retry(server_factory, monkeypatch):
    source, settings, _, _ = server_factory([{"body": BODY}] * 5)
    real_transport = settings["transport"]
    class DisconnectingResponse:
        def __init__(self, response):
            self.response = response
            self.status, self.headers = response.status, response.headers
            self.first = True
        def read(self, count):
            if self.first:
                self.first = False
                return self.response.read(min(7,count))
            raise TimeoutError("connection interrupted")
        def close(self):
            self.response.close()
    settings["transport"] = lambda *args: DisconnectingResponse(real_transport(*args))
    real_fsync = os.fsync
    synced_parts = []
    def fsync(fd):
        info = os.fstat(fd)
        for path in settings["build_root"].rglob("source.part"):
            if (path.stat().st_dev,path.stat().st_ino) == (info.st_dev,info.st_ino):
                synced_parts.append(path.stat().st_size)
        real_fsync(fd)
    monkeypatch.setattr("fiscal_sentry.ingestion.downloads.os.fsync", fsync)
    result = fetch_source(source, settings)
    assert result["state"] == "failed"
    assert result["error_code"] == "retry_exhausted"
    assert len(synced_parts) == 5
    assert all(size == 7 for size in synced_parts)


def test_completed_transfer_survives_lost_acknowledgement(server_factory):
    source, settings, requests, _ = server_factory([{"body": BODY}])
    first = fetch_source(source, settings)
    state_path = Path(first["state_path"])
    state = json.loads(state_path.read_text())
    state.update(result=None, attempts=5)
    state_path.write_text(json.dumps(state))
    recovered = fetch_source(source, settings)
    assert recovered["state"] == "verified"
    assert recovered["staged_path"] == first["staged_path"]
    assert len(requests) == 1


def test_slow_response_headers_obey_total_attempt_deadline(server_factory, monkeypatch):
    source, settings, requests, _ = server_factory([{"body": BODY, "slow_headers": True}] * 5)
    port = settings["test_server_port"]
    monkeypatch.setattr("fiscal_sentry.ingestion.downloads.http.client.HTTPSConnection",
        lambda host, port_arg, timeout: http.client.HTTPConnection("127.0.0.1", port, timeout=timeout))
    del settings["transport"]
    start = time.monotonic()
    result = fetch_source(source | {"timeout_seconds": 1}, settings)
    elapsed = time.monotonic() - start
    assert result["state"] == "failed"
    assert result["error_code"] == "retry_exhausted"
    assert result["attempts"] == 5
    assert len(requests) == 5
    assert elapsed < 6.5  # Five one-second attempts, with scheduling headroom.
    assert json.loads(Path(result["state_path"]).read_text())["result"] == result
