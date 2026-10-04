"""Safe domain codes shared by later service and HTTP boundaries."""


class FraudScoutError(Exception):
    """Expected domain failure; pass a safe public message, never secrets."""

    code = "domain_failure"
    http_status = 400


class IdempotencyConflict(FraudScoutError):
    code = "idempotency_conflict"
    http_status = 409


class StaleVersion(FraudScoutError):
    code = "stale_version"
    http_status = 412


class Forbidden(FraudScoutError):
    code = "forbidden"
    http_status = 403


class IntegrityFailure(FraudScoutError):
    code = "integrity_failure"
    http_status = 409


class CapabilityBlocked(FraudScoutError):
    code = "capability_blocked"
    http_status = 422
