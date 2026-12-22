"""Robust expense-anomaly detection (median/MAD modified z-score).

For every committed expense transaction the baseline is the set of expense
amounts in the same expense category and currency during the six complete
calendar months immediately *preceding* the transaction's month.  The
transaction is flagged when the absolute modified z-score is at least the
threshold and its absolute deviation from the baseline median is at least an
explicit floor.  Because each transaction is scored only against earlier
months there is no future leakage.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.core.categories import EXPENSE_CATEGORIES, merchant_key_for
from pvcfo.core.timeutil import parse_date
from pvcfo.db.models import Transaction
from pvcfo.engine.errors import EngineInputError
from pvcfo.engine.evaluation import binary_metrics

DEFAULT_Z_THRESHOLD = 3.5
DEFAULT_ABSOLUTE_FLOOR_MINOR = 500
DEFAULT_LOOKBACK_MONTHS = 6
DEFAULT_MIN_HISTORY = 3
MAD_TO_SIGMA = Decimal("0.6745")


def _round_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def median_mad(values: Iterable[Decimal | int]) -> tuple[Decimal, Decimal]:
    """Return ``(median, median_absolute_deviation)`` as Decimals."""
    ordered = sorted(Decimal(v) for v in values)
    if not ordered:
        return Decimal(0), Decimal(0)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        median = ordered[middle]
    else:
        median = (ordered[middle - 1] + ordered[middle]) / Decimal(2)
    deviations = sorted(abs(value - median) for value in ordered)
    if len(deviations) % 2:
        mad = deviations[middle]
    else:
        mad = (deviations[middle - 1] + deviations[middle]) / Decimal(2)
    return median, mad


def modified_z_score(
    value: Decimal | int,
    median: Decimal | int,
    mad: Decimal | int,
    *,
    fallback_fraction: Decimal = Decimal("0.10"),
) -> Decimal:
    """Robust modified z-score with a documented zero-MAD safeguard.

    When MAD is zero the scale falls back to ``max(fallback_fraction*|median|, 1)``
    so identical (or nearly identical) histories do not divide by zero.
    """
    x = Decimal(value)
    med = Decimal(median)
    scale = Decimal(mad)
    if scale <= 0:
        scale = max(abs(med) * Decimal(fallback_fraction), Decimal(1))
    return MAD_TO_SIGMA * (x - med) / scale


def _as_date(value: date | datetime | str, field: str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return parse_date(value)
    except (TypeError, ValueError) as exc:
        raise EngineInputError(f"Invalid {field}: {value!r}") from exc


def _month_index(value: date) -> int:
    return value.year * 12 + (value.month - 1)


def detect_anomalies(
    session: Session,
    workspace_id: str,
    as_of: date | datetime | str,
    *,
    threshold: float = DEFAULT_Z_THRESHOLD,
    absolute_floor_minor: int = DEFAULT_ABSOLUTE_FLOOR_MINOR,
    lookback_months: int = DEFAULT_LOOKBACK_MONTHS,
    min_history: int = DEFAULT_MIN_HISTORY,
    since: date | datetime | str | None = None,
    until: date | datetime | str | None = None,
) -> list[dict[str, Any]]:
    """Return robust anomaly candidates for expense transactions.

    By default every committed expense transaction up to ``as_of`` is scored
    (each against its own prior months).  ``since``/``until`` narrow the target
    window without changing the baselines.
    """
    if threshold <= 0:
        raise EngineInputError("threshold must be positive")
    if absolute_floor_minor < 0:
        raise EngineInputError("absolute_floor_minor must be non-negative")
    if lookback_months < 1:
        raise EngineInputError("lookback_months must be >= 1")
    if min_history < 1:
        raise EngineInputError("min_history must be >= 1")
    as_of_date = _as_date(as_of, "as_of")
    since_date = _as_date(since, "since") if since is not None else None
    until_date = _as_date(until, "until") if until is not None else as_of_date
    if until_date > as_of_date:
        until_date = as_of_date

    rows = session.execute(
        select(
            Transaction.id,
            Transaction.booking_date,
            Transaction.amount_minor,
            Transaction.currency,
            Transaction.category,
            Transaction.account_id,
            Transaction.counterparty_name,
        )
        .where(
            Transaction.workspace_id == workspace_id,
            Transaction.status == "committed",
            Transaction.amount_minor < 0,
            Transaction.category.in_(EXPENSE_CATEGORIES),
            Transaction.booking_date <= as_of_date,
        )
        .order_by(Transaction.booking_date.asc(), Transaction.id.asc())
    ).all()

    buckets: dict[tuple[str, str, int], list[Decimal]] = defaultdict(list)
    parsed: list[dict[str, Any]] = []
    for row in rows:
        tx_id, booking_date, amount_minor, currency, category, account_id, counterparty = row
        amount = Decimal(-int(amount_minor))
        parsed.append(
            {
                "transaction_id": tx_id,
                "booking_date": booking_date,
                "amount": amount,
                "currency": currency,
                "category": category,
                "account_id": account_id,
                "counterparty_name": counterparty,
                "month_index": _month_index(booking_date),
            }
        )
        buckets[(category, currency, _month_index(booking_date))].append(amount)

    threshold_decimal = Decimal(str(threshold))
    candidates: list[dict[str, Any]] = []
    for transaction in parsed:
        booking_date = transaction["booking_date"]
        if booking_date < (since_date or date.min) or booking_date > until_date:
            continue
        category = transaction["category"]
        currency = transaction["currency"]
        month_index = transaction["month_index"]
        baseline: list[Decimal] = []
        for offset in range(1, lookback_months + 1):
            baseline.extend(buckets.get((category, currency, month_index - offset), []))
        if len(baseline) < min_history:
            continue
        median, mad = median_mad(baseline)
        z_score = modified_z_score(transaction["amount"], median, mad)
        deviation = transaction["amount"] - median
        if abs(z_score) < threshold_decimal or abs(deviation) < Decimal(absolute_floor_minor):
            continue
        candidates.append(
            {
                "transaction_id": transaction["transaction_id"],
                "booking_date": booking_date.isoformat(),
                "category": category,
                "currency": currency,
                "amount_minor": _round_int(transaction["amount"]),
                "account_id": transaction["account_id"],
                "counterparty_name": transaction["counterparty_name"],
                "merchant_key": merchant_key_for(transaction["counterparty_name"]),
                "median_minor": _round_int(median),
                "mad_minor": _round_int(mad),
                "deviation_minor": _round_int(deviation),
                "modified_z_score": round(float(z_score), 4),
                "threshold": float(threshold),
                "absolute_floor_minor": int(absolute_floor_minor),
                "lookback_months": int(lookback_months),
                "reason": (
                    f"expense outlier vs {lookback_months} prior months: "
                    f"|modified z| {abs(float(z_score)):.2f} >= {float(threshold):.2f} and "
                    f"|deviation| {abs(_round_int(deviation))} >= {int(absolute_floor_minor)}"
                ),
                "reasons": ["modified_z_score", "absolute_deviation"],
            }
        )
    return candidates


def evaluate_anomalies(
    predicted: Iterable[Any],
    labels: Any,
    *,
    negative_keys: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Precision/recall/FPR for predicted anomaly transactions against labels.

    Predicted entries may be candidate dicts (``transaction_id``), id strings or
    objects with a ``transaction_id`` attribute.  Labels follow the shapes in
    :mod:`pvcfo.engine.evaluation`; transaction labels use
    ``is_anomaly``/``anomaly``/``label`` booleans when structured.
    """
    keys: list[str] = []
    if isinstance(predicted, Mapping):
        for key, value in predicted.items():
            if value:
                keys.append(str(key))
    else:
        for item in predicted:
            if isinstance(item, str):
                keys.append(item)
            elif isinstance(item, Mapping):
                value = (
                    item.get("transaction_id")
                    or item.get("tx_id")
                    or item.get("id")
                    or item.get("key")
                )
                if value is not None:
                    keys.append(str(value))
            else:
                value = getattr(item, "transaction_id", None) or getattr(item, "tx_id", None)
                if value is not None:
                    keys.append(str(value))
    return binary_metrics(
        keys,
        labels,
        key="transaction_id",
        aliases=("transaction_id", "tx_id", "id", "key"),
        label_fields=("is_anomaly", "anomaly", "label", "expected_anomaly", "expected"),
        negative_keys=negative_keys,
    )


# Alias matching the module's purpose phrase.
detect_expense_anomalies = detect_anomalies
