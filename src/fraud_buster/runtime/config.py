"""Validate settings without starting services, polling or connections."""

import ipaddress
from pathlib import Path
import re
import shutil
from urllib.parse import urlsplit

import psutil
from pydantic import SecretStr

_REQUIRED = {"HHS_DATA_ROOT", "FRAUD_BUSTER_BUILD_ROOT", "FRAUD_BUSTER_ARTIFACT_ROOT", "DATABASE_URL",
             "FRAUD_BUSTER_AUTH_MODE", "FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT", "FRAUD_BUSTER_SPILL_LIMIT"}
_DEFAULTS = {
    "FRAUD_BUSTER_BIND": "127.0.0.1", "FRAUD_BUSTER_ANALYTICS_THREADS": "4", "FRAUD_BUSTER_BUILD_CONCURRENCY": "1",
    "FRAUD_BUSTER_QUERY_TIMEOUT_SECONDS": "60", "FRAUD_BUSTER_QUERY_ROW_LIMIT": "10000",
    "FRAUD_BUSTER_QUERY_OUTPUT_LIMIT": "100MiB", "FRAUD_BUSTER_CATALOG_POLL_ENABLED": "false",
    "FRAUD_BUSTER_CATALOG_POLL_SECONDS": "604800", "FRAUD_BUSTER_OIDC_KEY_CACHE_SECONDS": "3600",
}
_OIDC = {"FRAUD_BUSTER_OIDC_ISSUER", "FRAUD_BUSTER_OIDC_AUDIENCE", "FRAUD_BUSTER_OIDC_JWKS_URL"}
_UNITS = {"KiB": 1024, "MiB": 1024**2, "GiB": 1024**3}


def _positive_integer(values: dict[str, str], key: str, ceiling: int | None = None) -> int:
    text = values[key]
    if not re.fullmatch(r"[0-9]+", text):
        raise ValueError(f"{key} must be a positive integer")
    number = int(text)
    if number <= 0 or (ceiling is not None and number > ceiling):
        raise ValueError(f"{key} is outside the supported limit")
    return number


def _bytes(values: dict[str, str], key: str) -> int:
    match = re.fullmatch(r"([1-9][0-9]*)(KiB|MiB|GiB)", values[key])
    if match is None:
        raise ValueError(f"{key} requires a positive KiB, MiB or GiB quantity")
    return int(match[1]) * _UNITS[match[2]]


def _https(value: str) -> bool:
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
        return False
    try:
        parsed = urlsplit(value)
        parsed.port  # Reject malformed/out-of-range ports before starting authentication.
        return (parsed.scheme == "https" and bool(parsed.hostname)
                and parsed.username is None and parsed.password is None and not parsed.fragment)
    except ValueError:
        return False


def validate_settings(values: dict[str, str]) -> dict[str, object]:
    """Validate an explicit mapping, not the entire process environment.

    Local mode requires a literal loopback address or localhost. OIDC mode
    requires HTTPS issuer/JWKS URLs and an audience; token validation and TLS
    termination belong to the later API/deployment modules. Roots must exist
    and be disjoint local directories. Object storage is introduced later.
    Database credentials are returned as SecretStr and never echoed in errors.
    """
    if not isinstance(values, dict) or any(not isinstance(k, str) or not isinstance(v, str)
                                            for k, v in values.items()):
        raise ValueError("Settings must be a string-to-string mapping")
    if values.keys() - (_REQUIRED | _DEFAULTS.keys() | _OIDC):
        raise ValueError("Unknown settings")
    if any(not values.get(key, "").strip() for key in _REQUIRED):
        raise ValueError("Missing required settings")
    resolved = _DEFAULTS | values
    mode = resolved["FRAUD_BUSTER_AUTH_MODE"]
    if mode not in {"local", "oidc"}:
        raise ValueError("Unsupported authentication mode")
    bind = resolved["FRAUD_BUSTER_BIND"]
    try:
        loopback = bind == "localhost" or ipaddress.ip_address(bind).is_loopback
    except ValueError as exc:
        raise ValueError("FRAUD_BUSTER_BIND must be an IP address or localhost") from exc
    if mode == "local" and not loopback:
        raise ValueError("Local development identity requires a loopback binding")
    if mode == "oidc" and (any(not resolved.get(key, "").strip() for key in _OIDC)
                           or not _https(resolved["FRAUD_BUSTER_OIDC_ISSUER"])
                           or not _https(resolved["FRAUD_BUSTER_OIDC_JWKS_URL"])):
        raise ValueError("OIDC requires HTTPS issuer/JWKS endpoints and an audience")
    roots = {}
    for key in ("HHS_DATA_ROOT", "FRAUD_BUSTER_BUILD_ROOT", "FRAUD_BUSTER_ARTIFACT_ROOT"):
        path = Path(resolved[key]).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise ValueError(f"{key} must be an existing absolute local directory")
        roots[key] = path.resolve()
    paths = list(roots.values())
    if any(a.is_relative_to(b) or b.is_relative_to(a)
           for i, a in enumerate(paths) for b in paths[i + 1:]):
        raise ValueError("Raw, build and published roots must be disjoint")
    try:
        database = urlsplit(resolved["DATABASE_URL"])
        if database.scheme not in {"postgres", "postgresql"} or not database.hostname or not database.path.strip("/"):
            raise ValueError
        # Accessing port catches malformed/out-of-range values without revealing credentials.
        database.port
    except ValueError:
        raise ValueError("DATABASE_URL must identify a PostgreSQL host and database") from None
    threads = _positive_integer(resolved, "FRAUD_BUSTER_ANALYTICS_THREADS")
    concurrency = _positive_integer(resolved, "FRAUD_BUSTER_BUILD_CONCURRENCY", 1)
    memory = _bytes(resolved, "FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT")
    spill = _bytes(resolved, "FRAUD_BUSTER_SPILL_LIMIT")
    try:
        available_memory = psutil.virtual_memory().available
        available_disk = shutil.disk_usage(roots["FRAUD_BUSTER_BUILD_ROOT"]).free
    except OSError as exc:
        raise ValueError("Cannot verify resource availability") from exc
    if memory >= available_memory:
        raise ValueError("Analytics memory limit must leave available memory headroom")
    if spill >= available_disk:
        raise ValueError("Spill limit must leave free disk headroom")
    query_timeout = _positive_integer(resolved, "FRAUD_BUSTER_QUERY_TIMEOUT_SECONDS", 60)
    query_rows = _positive_integer(resolved, "FRAUD_BUSTER_QUERY_ROW_LIMIT", 10000)
    query_bytes = _bytes(resolved, "FRAUD_BUSTER_QUERY_OUTPUT_LIMIT")
    if query_bytes > 100 * 1024**2:
        raise ValueError("Query output limit exceeds the pilot ceiling")
    poll = resolved["FRAUD_BUSTER_CATALOG_POLL_ENABLED"]
    if poll not in {"true", "false"}:
        raise ValueError("Catalog polling must be true or false")
    return {
        "raw_root": roots["HHS_DATA_ROOT"], "build_root": roots["FRAUD_BUSTER_BUILD_ROOT"],
        "artifact_root": roots["FRAUD_BUSTER_ARTIFACT_ROOT"], "database_url": SecretStr(resolved["DATABASE_URL"]),
        "auth_mode": mode, "bind": bind, "analytics_threads": threads, "build_concurrency": concurrency,
        "analytics_memory_limit_bytes": memory, "spill_limit_bytes": spill,
        "query_timeout_seconds": query_timeout, "query_row_limit": query_rows,
        "query_output_limit_bytes": query_bytes, "catalog_poll_enabled": poll == "true",
        "catalog_poll_seconds": _positive_integer(resolved, "FRAUD_BUSTER_CATALOG_POLL_SECONDS"),
        "oidc_issuer": resolved.get("FRAUD_BUSTER_OIDC_ISSUER") if mode == "oidc" else None,
        "oidc_audience": resolved.get("FRAUD_BUSTER_OIDC_AUDIENCE") if mode == "oidc" else None,
        "oidc_jwks_url": resolved.get("FRAUD_BUSTER_OIDC_JWKS_URL") if mode == "oidc" else None,
        "oidc_key_cache_seconds": _positive_integer(resolved, "FRAUD_BUSTER_OIDC_KEY_CACHE_SECONDS", 3600),
    }
