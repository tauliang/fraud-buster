from types import SimpleNamespace
from copy import deepcopy
import pytest

from fraud_buster.runtime.config import validate_settings


@pytest.fixture
def settings(tmp_path):
    roots = {}
    for key, name in [("HHS_DATA_ROOT", "raw"), ("FRAUD_BUSTER_BUILD_ROOT", "build"), ("FRAUD_BUSTER_ARTIFACT_ROOT", "published")]:
        path = tmp_path / name
        path.mkdir()
        roots[key] = str(path)
    return roots | {"DATABASE_URL": "postgresql://user:secret@localhost/fraud_buster",
                    "FRAUD_BUSTER_AUTH_MODE": "local", "FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT": "64MiB", "FRAUD_BUSTER_SPILL_LIMIT": "64MiB"}


def test_explicit_local_settings_and_default_limits(settings):
    result = validate_settings(settings)
    assert result["bind"] == "127.0.0.1"
    assert result["analytics_threads"] == 4
    assert result["build_concurrency"] == 1
    assert result["catalog_poll_enabled"] is False
    assert result["query_timeout_seconds"] == 60
    assert result["query_row_limit"] == 10000
    assert result["query_output_limit_bytes"] == 100 * 1024**2
    assert result["analytics_memory_limit_bytes"] == 64 * 1024**2
    assert result["database_url"].get_secret_value() == settings["DATABASE_URL"]
    assert "secret" not in repr(result)


@pytest.mark.parametrize("bind", ["0.0.0.0", "::", "192.0.2.1"])
def test_shared_mode_rejects_development_identity(settings, bind):
    with pytest.raises(ValueError, match="loopback"):
        validate_settings(settings | {"FRAUD_BUSTER_BIND": bind})


@pytest.mark.parametrize("bind", ["localhost", "::1", "127.0.0.2"])
def test_local_loopback_bindings(settings, bind):
    assert validate_settings(settings | {"FRAUD_BUSTER_BIND": bind})["bind"] == bind


def test_oidc_requires_explicit_issuer_audience_and_jwks(settings):
    shared = settings | {"FRAUD_BUSTER_AUTH_MODE": "oidc", "FRAUD_BUSTER_BIND": "0.0.0.0", "FRAUD_BUSTER_OIDC_ISSUER": "https://id.example.test/",
                         "FRAUD_BUSTER_OIDC_AUDIENCE": "fraud-buster", "FRAUD_BUSTER_OIDC_JWKS_URL": "https://id.example.test/keys"}
    result = validate_settings(shared)
    assert result["auth_mode"] == "oidc"
    assert result["oidc_issuer"] == "https://id.example.test/"
    assert result["oidc_key_cache_seconds"] == 3600
    for key in ["FRAUD_BUSTER_OIDC_ISSUER", "FRAUD_BUSTER_OIDC_AUDIENCE", "FRAUD_BUSTER_OIDC_JWKS_URL"]:
        partial = shared.copy()
        del partial[key]
        with pytest.raises(ValueError):
            validate_settings(partial)
    with pytest.raises(ValueError):
        validate_settings(shared | {"FRAUD_BUSTER_OIDC_ISSUER": "http://id.example.test"})


@pytest.mark.parametrize("endpoint", ["https://id.example.test:not-a-port/keys",
    "https://id.example.test:99999/keys", "https://bad host/keys",
    "https://bad\thost/keys", "https://id.example.test/ke\nys", "https://id.example.test/keys\x00"])
@pytest.mark.parametrize("key", ["FRAUD_BUSTER_OIDC_ISSUER", "FRAUD_BUSTER_OIDC_JWKS_URL"])
def test_oidc_rejects_malformed_endpoints_at_startup(settings, key, endpoint):
    shared = settings | {"FRAUD_BUSTER_AUTH_MODE": "oidc", "FRAUD_BUSTER_OIDC_ISSUER": "https://id.example.test/",
                         "FRAUD_BUSTER_OIDC_AUDIENCE": "fraud-buster", "FRAUD_BUSTER_OIDC_JWKS_URL": "https://id.example.test/keys"}
    with pytest.raises(ValueError, match="OIDC"):
        validate_settings(shared | {key: endpoint})


@pytest.mark.parametrize("key", ["HHS_DATA_ROOT", "FRAUD_BUSTER_BUILD_ROOT", "FRAUD_BUSTER_ARTIFACT_ROOT", "DATABASE_URL",
                                "FRAUD_BUSTER_AUTH_MODE", "FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT", "FRAUD_BUSTER_SPILL_LIMIT"])
def test_missing_required_settings(settings, key):
    del settings[key]
    with pytest.raises(ValueError):
        validate_settings(settings)


@pytest.mark.parametrize("key,value", [("FRAUD_BUSTER_AUTH_MODE", "magic"), ("FRAUD_BUSTER_BIND", "not-an-address"),
    ("FRAUD_BUSTER_ANALYTICS_THREADS", "0"), ("FRAUD_BUSTER_ANALYTICS_THREADS", "-2"), ("FRAUD_BUSTER_ANALYTICS_THREADS", "1.5"),
    ("FRAUD_BUSTER_BUILD_CONCURRENCY", "2"), ("FRAUD_BUSTER_ANALYTICS_MEMORY_LIMIT", "0GiB"), ("FRAUD_BUSTER_SPILL_LIMIT", "-1MiB"),
    ("FRAUD_BUSTER_QUERY_TIMEOUT_SECONDS", "61"), ("FRAUD_BUSTER_QUERY_ROW_LIMIT", "10001"),
    ("FRAUD_BUSTER_QUERY_OUTPUT_LIMIT", "101MiB"), ("FRAUD_BUSTER_CATALOG_POLL_ENABLED", "maybe"),
    ("FRAUD_BUSTER_CATALOG_POLL_SECONDS", "0"), ("FRAUD_BUSTER_OIDC_KEY_CACHE_SECONDS", "3601"), ("UNKNOWN", "x")])
def test_invalid_or_missing_input(settings, key, value):
    with pytest.raises(ValueError):
        validate_settings(settings | {key: value})


def test_nonstring_values_are_rejected(settings):
    with pytest.raises(ValueError):
        validate_settings(settings | {"FRAUD_BUSTER_ANALYTICS_THREADS": 4})


@pytest.mark.parametrize("path", ["relative/path", "/definitely/missing", "s3://bucket/raw"])
def test_missing_or_unsupported_root(settings, path):
    with pytest.raises(ValueError):
        validate_settings(settings | {"HHS_DATA_ROOT": path})


def test_overlapping_or_symlinked_roots_are_rejected(settings, tmp_path):
    nested = tmp_path / "raw" / "build"
    nested.mkdir()
    with pytest.raises(ValueError):
        validate_settings(settings | {"FRAUD_BUSTER_BUILD_ROOT": str(nested)})
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path / "raw", target_is_directory=True)
    with pytest.raises(ValueError):
        validate_settings(settings | {"FRAUD_BUSTER_ARTIFACT_ROOT": str(alias)})


def test_database_validation_does_not_disclose_credentials(settings):
    with pytest.raises(ValueError) as error:
        validate_settings(settings | {"DATABASE_URL": "https://user:very-private@localhost/db"})
    assert "very-private" not in str(error.value)


def test_resource_limits_leave_memory_and_disk_headroom(settings, monkeypatch):
    monkeypatch.setattr("fraud_buster.runtime.config.psutil.virtual_memory", lambda: SimpleNamespace(available=32 * 1024**2))
    with pytest.raises(ValueError, match="memory"):
        validate_settings(settings)
    monkeypatch.setattr("fraud_buster.runtime.config.psutil.virtual_memory", lambda: SimpleNamespace(available=1024**3))
    monkeypatch.setattr("fraud_buster.runtime.config.shutil.disk_usage", lambda _: SimpleNamespace(free=32 * 1024**2))
    with pytest.raises(ValueError, match="[Ss]pill"):
        validate_settings(settings)


def test_partial_failure_is_visible(settings, monkeypatch):
    def unavailable(_):
        raise OSError("disk unavailable")
    monkeypatch.setattr("fraud_buster.runtime.config.shutil.disk_usage", unavailable)
    with pytest.raises(ValueError, match="resource"):
        validate_settings(settings)


def test_repeated_execution(settings):
    original = deepcopy(settings)
    assert validate_settings(settings) == validate_settings(settings)
    assert settings == original


def test_changed_input_version(settings):
    assert validate_settings(settings)["analytics_threads"] != validate_settings(settings | {"FRAUD_BUSTER_ANALYTICS_THREADS": "2"})["analytics_threads"]


def test_catalog_polling_is_only_configuration(settings):
    result = validate_settings(settings | {"FRAUD_BUSTER_CATALOG_POLL_ENABLED": "true", "FRAUD_BUSTER_CATALOG_POLL_SECONDS": "86400"})
    assert result["catalog_poll_enabled"] is True
    assert result["catalog_poll_seconds"] == 86400
