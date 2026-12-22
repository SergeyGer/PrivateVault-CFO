"""Clock abstraction and UTC helpers for the Financial Privacy Gateway.

The gateway takes time from an injected clock so tests can exercise token,
request, capture and circuit-breaker expiry without sleeping.  Persisted
timestamps are naive UTC (matching the rest of PrivateVault CFO).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any


def to_naive_utc(value: datetime) -> datetime:
    """Return a naive UTC datetime (naive inputs are assumed to be UTC)."""
    if value.tzinfo is not None:
        return value.astimezone(UTC).replace(tzinfo=None)
    return value


def iso_utc(value: datetime | str | None) -> str | None:
    """Render a timestamp as ISO-8601 UTC with a trailing ``Z``."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    naive = to_naive_utc(value)
    return naive.isoformat() + "Z"


class Clock:
    """Interface used by the gateway service and provider adapters."""

    def now(self) -> datetime:  # pragma: no cover - interface
        raise NotImplementedError

    def monotonic(self) -> float:  # pragma: no cover - interface
        raise NotImplementedError

    def sleep(self, seconds: float) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class SystemClock(Clock):
    """Wall clock + monotonic clock used in production."""

    def now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None, microsecond=0)

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


def parse_requested_at(value: Any) -> datetime:
    """Parse an ISO-8601 request timestamp to naive UTC.

    Raises ``ValueError`` for anything that is not a string or cannot be
    parsed; callers turn that into a safe 4xx envelope error.
    """
    from pvcfo.core.timeutil import utcfromiso

    if not isinstance(value, str) or not value.strip():
        raise ValueError("requested_at must be an ISO-8601 timestamp")
    return utcfromiso(value.strip())
