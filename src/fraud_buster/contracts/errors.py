"""Safe domain codes shared by later service and HTTP boundaries."""


class FraudBusterError(Exception):
    """Expected domain failure; pass a safe public message, never secrets."""

    code = "domain_failure"
    http_status = 400


class IdempotencyConflict(FraudBusterError):
    code = "idempotency_conflict"
    http_status = 409


class StaleVersion(FraudBusterError):
    code = "stale_version"
    http_status = 412


class Forbidden(FraudBusterError):
    code = "forbidden"
    http_status = 403


class IntegrityFailure(FraudBusterError):
    code = "integrity_failure"
    http_status = 409


class CapabilityBlocked(FraudBusterError):
    code = "capability_blocked"
    http_status = 422
