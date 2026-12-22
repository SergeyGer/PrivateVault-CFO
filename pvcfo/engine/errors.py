"""Engine input errors that behave as both API validation and plain ValueError."""

from __future__ import annotations

from pvcfo.core.errors import ValidationError


class EngineInputError(ValidationError, ValueError):
    """Invalid engine input (maps to API 422 but is also a ValueError)."""

    code = "VALIDATION_ERROR"
    status_code = 422
