"""Ledger-specific error types.

These extend :mod:`pvcfo.core.errors` so the API can map them to stable error
envelopes.  The generic errors already defined in core (``FXRateError``,
``UnbalancedEntryError``, ``LedgerError``) are reused where possible.
"""

from __future__ import annotations

from pvcfo.core.errors import ConflictError, ValidationError


class DuplicateTransactionError(ConflictError):
    """A transaction with the same account/fingerprint already exists."""

    code = "DUPLICATE_TRANSACTION"
    status_code = 409


class ImmutableFieldError(ValidationError):
    """Attempt to change a field that is immutable after posting."""

    code = "IMMUTABLE_FIELD"


class CategoryChangeNotAllowedError(ConflictError):
    """Category changes to/from transfer or opening_balance are forbidden."""

    code = "CATEGORY_CHANGE_NOT_ALLOWED"
    status_code = 409
