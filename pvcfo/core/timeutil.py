"""UTC time and calendar helpers.

Persisted timestamps are naive UTC (SQLite does not preserve timezone
information); business dates are ``datetime.date`` values.  Calendar arithmetic
is always explicit and closed-interval-free to keep forecasts reproducible.
"""

from __future__ import annotations

import calendar
from datetime import UTC, date, datetime, timedelta


def utcnow() -> datetime:
    """Current UTC timestamp as a naive datetime, truncated to seconds."""
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def utcnow_iso() -> str:
    return utcnow().replace(microsecond=0).isoformat() + "Z"


def utcfromiso(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(UTC).replace(tzinfo=None)
    return parsed


def parse_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    # Accept ISO dates and common bank formats; callers may pre-normalise.
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date format: {value!r}")


def month_start(value: date) -> date:
    return value.replace(day=1)


def add_months(value: date, months: int) -> date:
    """Shift a date by whole months, clamping to the last valid day."""
    total = (value.year * 12 + (value.month - 1)) + months
    year, month_index = divmod(total, 12)
    month = month_index + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def month_end(value: date) -> date:
    return value.replace(day=calendar.monthrange(value.year, value.month)[1])


def month_sequence(start: date, count: int) -> list[date]:
    """Return first-of-month dates for ``count`` months starting at ``start``."""
    first = month_start(start)
    return [add_months(first, i) for i in range(count)]


def month_label(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def month_bounds(value: date) -> tuple[date, date]:
    first = month_start(value)
    return first, month_end(first)


def days_between(later: date, earlier: date) -> int:
    return (later - earlier).days


def date_range_inclusive(start: date, end: date) -> list[date]:
    if end < start:
        return []
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def next_month(value: date) -> date:
    return add_months(month_start(value), 1)


def previous_month(value: date) -> date:
    return add_months(month_start(value), -1)


def rolling_window_months(as_of: date, months: int) -> tuple[date, date]:
    """Return [start, end] covering the last ``months`` complete months."""
    end_month = previous_month(as_of)
    start_month = add_months(end_month, -(months - 1))
    return month_start(start_month), month_end(end_month)
