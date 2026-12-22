"""Typed application errors with stable, safe error codes.

The API never leaks stack traces or raw payloads to clients.  Every error is
mapped to ``{"error": {"code", "message", "details"}}``.  Codes are part of the
local API contract and are referenced by security tests.
"""

from __future__ import annotations

from typing import Any


class PVCError(Exception):
    """Base class for all expected application errors."""

    code = "PVC_ERROR"
    status_code = 400

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        self.code = code or type(self).code
        self.status_code = status_code or type(self).status_code
        self.message = message or self.code.replace("_", " ").capitalize()
        self.details = details
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details is not None:
            payload["details"] = self.details
        return {"error": payload}


class AuthError(PVCError):
    code = "AUTH_REQUIRED"
    status_code = 401


class InvalidCredentialsError(AuthError):
    code = "AUTH_INVALID"


class CSRFError(PVCError):
    code = "CSRF_INVALID"
    status_code = 403


class ForbiddenError(PVCError):
    code = "FORBIDDEN"
    status_code = 403


class DemoRestrictedError(PVCError):
    code = "DEMO_RESTRICTED"
    status_code = 403


class RateLimitedError(PVCError):
    code = "RATE_LIMITED"
    status_code = 429


class NotFoundError(PVCError):
    code = "NOT_FOUND"
    status_code = 404


class ValidationError(PVCError):
    code = "VALIDATION_ERROR"
    status_code = 422


class ConflictError(PVCError):
    code = "CONFLICT"
    status_code = 409


class SnapshotChangedError(ConflictError):
    code = "SNAPSHOT_CHANGED"


class ConsentError(PVCError):
    code = "CONSENT_INVALID"
    status_code = 403


class PolicyDeniedError(PVCError):
    code = "POLICY_DENIED"
    status_code = 403


class ImportError_(PVCError):
    code = "IMPORT_ERROR"
    status_code = 422


class ImportInvalidFileError(ImportError_):
    code = "IMPORT_INVALID_FILE"


class ImportTooLargeError(PVCError):
    code = "IMPORT_TOO_LARGE"
    status_code = 413


class ImportTooManyPagesError(ImportError_):
    code = "IMPORT_TOO_MANY_PAGES"


class ImportUnsupportedError(ImportError_):
    code = "IMPORT_UNSUPPORTED"


class ImportEncryptedError(ImportError_):
    code = "IMPORT_ENCRYPTED"


class ImportMalformedError(ImportError_):
    code = "IMPORT_MALFORMED"


class ImportNotReviewableError(ConflictError):
    code = "IMPORT_NOT_REVIEWABLE"


class ReconciliationError(PVCError):
    code = "RECONCILIATION_MISMATCH"
    status_code = 409


class LedgerError(PVCError):
    code = "LEDGER_ERROR"
    status_code = 422


class FXRateError(LedgerError):
    code = "FX_RATE_MISSING"


class UnbalancedEntryError(LedgerError):
    code = "UNBALANCED_ENTRY"


class GatewayError(PVCError):
    code = "GATEWAY_ERROR"
    status_code = 502


class GatewayUnavailableError(GatewayError):
    code = "GATEWAY_UNAVAILABLE"
    status_code = 503


class ProviderUnavailableError(GatewayError):
    code = "PROVIDER_UNAVAILABLE"
    status_code = 503


class MarketDataError(PVCError):
    code = "MARKET_DATA_ERROR"
    status_code = 503


class IdempotencyConflictError(ConflictError):
    code = "IDEMPOTENCY_CONFLICT"
