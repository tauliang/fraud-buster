import pytest
from fiscal_sentry.contracts.errors import FiscalSentryError, IdempotencyConflict, StaleVersion, Forbidden, IntegrityFailure, CapabilityBlocked


@pytest.mark.parametrize("error,code,status", [(IdempotencyConflict, "idempotency_conflict", 409),
    (StaleVersion, "stale_version", 412), (Forbidden, "forbidden", 403),
    (IntegrityFailure, "integrity_failure", 409), (CapabilityBlocked, "capability_blocked", 422)])
def test_domain_failure_has_safe_api_contract(error, code, status):
    failure = error("Operation cannot proceed")
    assert isinstance(failure, FiscalSentryError)
    assert str(failure) == "Operation cannot proceed"
    assert failure.code == code
    assert failure.http_status == status
