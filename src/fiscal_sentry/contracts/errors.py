"""Safe domain codes shared by later service and HTTP boundaries."""


class FiscalSentryError(Exception):
    """Expected domain failure; pass a safe public message, never secrets."""

    code = "domain_failure"
    http_status = 400


class IdempotencyConflict(FiscalSentryError):
    code = "idempotency_conflict"
    http_status = 409


class StaleVersion(FiscalSentryError):
    code = "stale_version"
    http_status = 412


class Forbidden(FiscalSentryError):
    code = "forbidden"
    http_status = 403


class IntegrityFailure(FiscalSentryError):
    code = "integrity_failure"
    http_status = 409


class CapabilityBlocked(FiscalSentryError):
    code = "capability_blocked"
    http_status = 422
