"""Deterministic recurring-payment detection and persistence.

A recurring candidate is a group of committed *expense* transactions sharing a
merchant key and currency.  The median interval between occurrences determines
the cadence; the median absolute deviation (MAD) of amounts bounds the amount
tolerance.  Candidates get deterministic UUID5 ids derived from
``("recurring", workspace_id, merchant_key, currency)`` so they keep the same
identity before and after persistence.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pvcfo.core.canonical import stable_uuid
from pvcfo.core.categories import EXPENSE_CATEGORIES, MERCHANT_BY_KEY, merchant_key_for
from pvcfo.core.errors import NotFoundError
from pvcfo.core.timeutil import add_months, parse_date, utcnow
from pvcfo.db.models import RecurringItem, Transaction
from pvcfo.engine.errors import EngineInputError
from pvcfo.engine.evaluation import binary_metrics, item_status

CADENCE_RANGES: dict[str, tuple[int, int]] = {
    "weekly": (5, 9),
    "monthly": (26, 35),
    "quarterly": (80, 100),
    "annual": (340, 390),
}
CADENCE_ORDER: tuple[str, ...] = ("weekly", "monthly", "quarterly", "annual")
MIN_OCCURRENCES: dict[str, int] = {"weekly": 4, "monthly": 3, "quarterly": 3, "annual": 3}
AMOUNT_Z_TOLERANCE = Decimal("3.5")
MAD_SCALE = Decimal("0.6745")
AMOUNT_RELATIVE_FLOOR = Decimal("0.10")
AMOUNT_ABSOLUTE_FLOOR = Decimal("100")


def _median(values: Iterable[Decimal | int]) -> Decimal:
    ordered = sorted(Decimal(v) for v in values)
    if not ordered:
        return Decimal(0)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / Decimal(2)


def _mad(values: Iterable[Decimal | int], median: Decimal) -> Decimal:
    return _median([abs(Decimal(v) - median) for v in values])


def _round_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _as_of_date(as_of: date | datetime | str) -> date:
    if isinstance(as_of, datetime):
        return as_of.date()
    if isinstance(as_of, date):
        return as_of
    return parse_date(as_of)


def _cadence_for_interval(median_interval: Decimal) -> str | None:
    for cadence in CADENCE_ORDER:
        low, high = CADENCE_RANGES[cadence]
        if Decimal(low) <= median_interval <= Decimal(high):
            return cadence
    return None


def _parse_row(row: Any) -> tuple[str, str, int, str, date, str | None]:
    """Return (merchant_key, text, expense_amount, currency, date, tx_id)."""
    tx_id, booking_date, amount_minor, currency, category, counterparty, description, reference = row
    text = (counterparty or "").strip() or (description or "").strip() or (reference or "").strip()
    return merchant_key_for(text), text, -int(amount_minor), currency, booking_date, tx_id


def detect_recurring_candidates(
    session: Session, workspace_id: str, as_of: date | datetime | str
) -> list[dict[str, Any]]:
    """Detect recurring candidates up to ``as_of`` without writing to the DB.

    Groups committed expense transactions (negative primary-account delta) by
    ``(merchant_key, currency)``.  Returns candidate dicts containing the stable
    item id and the fields used to upsert a ``RecurringItem``; candidates are
    sorted by ``(merchant_key, currency)`` for deterministic snapshots.
    """
    as_of_date = _as_of_date(as_of)
    rows = session.execute(
        select(
            Transaction.id,
            Transaction.booking_date,
            Transaction.amount_minor,
            Transaction.currency,
            Transaction.category,
            Transaction.counterparty_name,
            Transaction.description,
            Transaction.reference,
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

    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        merchant_key, text, amount, currency, booking_date, tx_id = _parse_row(row)
        if merchant_key == "unknown":
            continue
        groups[(merchant_key, currency)].append(
            {
                "transaction_id": tx_id,
                "date": booking_date,
                "amount": amount,
                "text": text,
                "category": row[4],
            }
        )

    candidates: list[dict[str, Any]] = []
    for (merchant_key, currency), entries in sorted(groups.items()):
        if len(entries) < 3:
            continue
        # Known variable-spend merchants are never classified as recurring on
        # cadence alone; the catalogue records which merchants are contractual
        # or subscription-like.  Unknown merchants still need strong cadence and
        # amount evidence below.
        known = MERCHANT_BY_KEY.get(merchant_key)
        if known is not None and not known.recurring:
            continue
        amounts = [Decimal(item["amount"]) for item in entries]
        median_amount = _median(amounts)
        mad_amount = _mad(amounts, median_amount)
        tolerance = max(
            AMOUNT_Z_TOLERANCE * mad_amount / MAD_SCALE,
            AMOUNT_RELATIVE_FLOOR * median_amount,
            AMOUNT_ABSOLUTE_FLOOR,
        )
        in_tolerance = [
            item for item in entries if abs(Decimal(item["amount"]) - median_amount) <= tolerance
        ]
        # Recompute robust statistics on the consistent subset.
        consistent_amounts = [Decimal(item["amount"]) for item in in_tolerance]
        median_amount = _median(consistent_amounts)
        mad_amount = _mad(consistent_amounts, median_amount)
        dates = [item["date"] for item in in_tolerance]
        intervals = [Decimal((b - a).days) for a, b in zip(dates, dates[1:], strict=False)]
        if not intervals:
            continue
        median_interval = _median(intervals)
        cadence = _cadence_for_interval(median_interval)
        if cadence is None:
            continue
        required = MIN_OCCURRENCES[cadence]
        if len(in_tolerance) < required:
            continue

        interval_mad = _mad(intervals, median_interval)
        count_score = min(1.0, len(in_tolerance) / float(required + 3))
        interval_score = 1.0 - min(
            1.0, float(interval_mad / max(median_interval, Decimal(1))) / 0.35
        )
        amount_score = (
            1.0
            - min(1.0, float(mad_amount / max(median_amount, Decimal(1))) / 0.35)
            if median_amount > 0
            else 1.0
        )
        consistency_ratio = len(in_tolerance) / len(entries)
        confidence = round(
            max(
                0.0,
                min(
                    1.0,
                    0.40 * count_score
                    + 0.30 * interval_score
                    + 0.20 * amount_score
                    + 0.10 * consistency_ratio,
                ),
            ),
            4,
        )

        average_amount = _round_int(sum(consistent_amounts) / Decimal(len(consistent_amounts)))
        last_seen = dates[-1]
        if cadence == "weekly":
            next_expected = last_seen + timedelta(days=7)
        elif cadence == "monthly":
            next_expected = add_months(last_seen, 1)
        elif cadence == "quarterly":
            next_expected = add_months(last_seen, 3)
        else:
            next_expected = add_months(last_seen, 12)

        latest = in_tolerance[-1]
        display_name = (latest["text"] or merchant_key).strip()[:160]
        category = latest["category"]
        item_id = stable_uuid("recurring", workspace_id, merchant_key, currency)
        evidence = {
            "transaction_ids": [item["transaction_id"] for item in in_tolerance],
            "median_amount_minor": _round_int(median_amount),
            "mad_amount_minor": _round_int(mad_amount),
            "median_interval_days": float(median_interval),
            "tolerance_minor": _round_int(tolerance),
            "occurrence_count": len(in_tolerance),
            "candidate_occurrences": len(entries),
        }
        candidates.append(
            {
                "item_id": item_id,
                "merchant_key": merchant_key,
                "display_name": display_name,
                "category": category,
                "cadence": cadence,
                "average_amount_minor": average_amount,
                "currency": currency,
                "occurrence_count": len(in_tolerance),
                "confidence": confidence,
                "status": "suspected",
                "last_seen_date": last_seen,
                "next_expected_date": next_expected,
                "evidence": evidence,
            }
        )

    return candidates


def _apply_candidate(item: RecurringItem, candidate: Mapping[str, Any]) -> None:
    item.display_name = candidate["display_name"]
    item.category = candidate["category"]
    item.cadence = candidate["cadence"]
    item.average_amount_minor = int(candidate["average_amount_minor"])
    item.occurrence_count = int(candidate["occurrence_count"])
    item.confidence = float(candidate["confidence"])
    item.last_seen_date = candidate["last_seen_date"]
    item.next_expected_date = candidate["next_expected_date"]
    item.evidence = dict(candidate["evidence"])
    item.updated_at = utcnow()


def refresh_recurring_items(
    session: Session, workspace_id: str, as_of: date | datetime | str
) -> list[RecurringItem]:
    """Upsert detected recurring items, preserving confirmed/dismissed status.

    Existing confirmed/dismissed statuses are never overwritten.  Suspected
    items that no longer pass detection are removed (they can be re-detected);
    confirmed or dismissed items are retained so user decisions are not
    silently discarded.  Returns all workspace items sorted by
    ``(merchant_key, currency)``.
    """
    as_of_date = _as_of_date(as_of)
    candidates = detect_recurring_candidates(session, workspace_id, as_of_date)
    candidate_keys = {(c["merchant_key"], c["currency"]) for c in candidates}
    existing = session.scalars(
        select(RecurringItem).where(RecurringItem.workspace_id == workspace_id)
    ).all()
    by_key = {(item.merchant_key, item.currency): item for item in existing}

    for candidate in candidates:
        key = (candidate["merchant_key"], candidate["currency"])
        item = by_key.get(key)
        if item is not None:
            _apply_candidate(item, candidate)
            continue
        item = RecurringItem(
            id=candidate["item_id"],
            workspace_id=workspace_id,
            merchant_key=candidate["merchant_key"],
            display_name=candidate["display_name"],
            category=candidate["category"],
            cadence=candidate["cadence"],
            average_amount_minor=int(candidate["average_amount_minor"]),
            currency=candidate["currency"],
            occurrence_count=int(candidate["occurrence_count"]),
            confidence=float(candidate["confidence"]),
            status="suspected",
            last_seen_date=candidate["last_seen_date"],
            next_expected_date=candidate["next_expected_date"],
            evidence=dict(candidate["evidence"]),
        )
        try:
            with session.begin_nested():
                session.add(item)
                session.flush()
            by_key[key] = item
        except IntegrityError:
            # A concurrent refresh created the same deterministic id/key.
            existing = session.scalars(
                select(RecurringItem).where(
                    RecurringItem.workspace_id == workspace_id,
                    RecurringItem.merchant_key == candidate["merchant_key"],
                    RecurringItem.currency == candidate["currency"],
                )
            ).first()
            if existing is not None:
                _apply_candidate(existing, candidate)
                by_key[key] = existing
            else:
                raise

    for item in existing:
        if (item.merchant_key, item.currency) not in candidate_keys and item.status == "suspected":
            session.delete(item)
    session.flush()
    return list(
        session.scalars(
            select(RecurringItem)
            .where(RecurringItem.workspace_id == workspace_id)
            .order_by(
                RecurringItem.merchant_key.asc(),
                RecurringItem.currency.asc(),
                RecurringItem.id.asc(),
            )
        ).all()
    )


def _resolve_item(session: Session, workspace_id: Any, item_id: str | None) -> RecurringItem:
    if isinstance(workspace_id, RecurringItem) and item_id is None:
        item = workspace_id
        if item.workspace_id and item.id:
            return item
        raise NotFoundError("Recurring item not found")
    if not item_id:
        raise NotFoundError("Recurring item not found")
    item = session.get(RecurringItem, item_id)
    if item is None or item.workspace_id != workspace_id:
        raise NotFoundError(f"Recurring item {item_id!r} not found")
    return item


def confirm_recurring(
    session: Session, workspace_id: Any, item_id: str | None = None
) -> RecurringItem:
    """Set a recurring item's status to ``confirmed`` (no commit)."""
    item = _resolve_item(session, workspace_id, item_id)
    item.status = "confirmed"
    item.updated_at = utcnow()
    session.flush()
    return item


def dismiss_recurring(
    session: Session, workspace_id: Any, item_id: str | None = None
) -> RecurringItem:
    """Set a recurring item's status to ``dismissed`` (no commit)."""
    item = _resolve_item(session, workspace_id, item_id)
    item.status = "dismissed"
    item.updated_at = utcnow()
    session.flush()
    return item


def monthly_equivalent_minor(item_or_cadence: Any, amount_minor: int | None = None) -> int:
    """Convert a recurring amount to its monthly equivalent (minor units).

    Accepts a ``RecurringItem``/``RecurringView``/dict, a cadence string, or
    ``(cadence, amount_minor)``.  Weekly = amount*52/12, quarterly = amount/3,
    annual = amount/12, monthly = amount; all rounded half-up.
    """
    cadence: Any = item_or_cadence
    amount = amount_minor
    if isinstance(item_or_cadence, Mapping):
        cadence = item_or_cadence.get("cadence")
        if amount is None:
            amount = item_or_cadence.get("average_amount_minor")
    elif not isinstance(item_or_cadence, str):
        cadence = getattr(item_or_cadence, "cadence", None)
        if amount is None:
            amount = getattr(item_or_cadence, "average_amount_minor", None)
    if amount is None:
        raise EngineInputError("Recurring amount is required")
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise EngineInputError("Recurring amount must be an integer in minor units")
    name = str(cadence or "").strip().lower()
    if name == "weekly":
        monthly = Decimal(amount) * Decimal(52) / Decimal(12)
    elif name == "monthly":
        monthly = Decimal(amount)
    elif name == "quarterly":
        monthly = Decimal(amount) / Decimal(3)
    elif name in {"annual", "annually", "yearly"}:
        monthly = Decimal(amount) / Decimal(12)
    else:
        raise EngineInputError(f"Unsupported recurring cadence: {cadence!r}")
    return _round_int(monthly)


def total_monthly_equivalent_minor(
    items: Iterable[Any], *, include_dismissed: bool = False
) -> int:
    """Sum monthly equivalents for an iterable of recurring items/views/dicts."""
    total = 0
    for item in items:
        if not include_dismissed and item_status(item) == "dismissed":
            continue
        total += monthly_equivalent_minor(item)
    return total


def evaluate_recurring(
    predicted: Iterable[Any],
    labels: Any,
    *,
    negative_keys: Iterable[str] | None = None,
    include_dismissed: bool = False,
) -> dict[str, Any]:
    """Precision/recall/FPR for predicted recurring items against labels.

    Predicted items are keyed by ``merchant_key``.  Dismissed items are treated
    as non-predictions unless ``include_dismissed=True``.  ``labels`` accepts
    the shapes documented in :mod:`pvcfo.engine.evaluation`.
    """
    keys: list[str] = []
    for item in predicted:
        if not include_dismissed and item_status(item) == "dismissed":
            continue
        if isinstance(item, Mapping):
            key = item.get("merchant_key") or item.get("key")
        else:
            key = getattr(item, "merchant_key", None) or getattr(item, "key", None)
        if key:
            keys.append(str(key))
    return binary_metrics(
        keys,
        labels,
        key="merchant_key",
        aliases=("merchant_key", "key"),
        label_fields=("is_recurring", "recurring", "label", "expected_recurring", "expected"),
        negative_keys=negative_keys,
    )


# Friendly alias used by some callers/benchmarks.
detect_recurring = detect_recurring_candidates
