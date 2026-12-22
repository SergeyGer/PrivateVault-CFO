"""FX lookup and conversion over the authoritative ledger database.

Rates are stored as integer micros: ``1 base = rate_micros / 1e8 quote``.
Lookups always use the latest row with ``as_of_date <= target``.  A missing
rate raises :class:`FXRateError`; there is never a silent 1:1 fallback.  An
inverse quotation is derived with 38-digit Decimal precision and explicitly
flagged ``direct=False``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import new_id
from pvcfo.core.errors import FXRateError
from pvcfo.core.money import apply_rate_minor, normalise_currency
from pvcfo.core.timeutil import parse_date, utcnow
from pvcfo.db.models import FxRate

_MICROS = Decimal(100_000_000)


@dataclass(frozen=True)
class FxQuote:
    rate: Decimal
    rate_micros: int
    as_of_date: date
    source: str
    stale: bool
    direct: bool


def stale_threshold_days(stale_hours: int | float) -> int:
    """Hours converted to whole days rounded up (72h -> 3 days)."""
    hours = max(0.0, float(stale_hours))
    return int(math.ceil(hours / 24.0))


def is_stale_date(quote_date: date, reference_date: date, stale_hours: int | float) -> bool:
    """True when ``reference_date - quote_date`` exceeds the threshold.

    The threshold is rounded up to whole days; a quote exactly at the threshold
    is still considered fresh (the contract uses a strict ``>`` comparison).
    """
    return (reference_date - quote_date).days > stale_threshold_days(stale_hours)


def format_rate(rate: Decimal, places: int = 12) -> str:
    """Display/storage string for a rate, trimmed to at most ``places`` decimals."""
    quantum = Decimal(1).scaleb(-places)
    text = format(rate.quantize(quantum, rounding=ROUND_HALF_UP), "f")
    text = text.rstrip("0").rstrip(".")
    return text or "0"


def _as_date(value: date | datetime | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return parse_date(value)


def _stale(quote_date: date, target_date: date, settings: Settings) -> bool:
    return is_stale_date(quote_date, target_date, settings.market_stale_hours)


def _latest_row(
    session: Session, base_currency: str, quote_currency: str, target_date: date
) -> FxRate | None:
    return session.scalars(
        select(FxRate)
        .where(
            FxRate.base_currency == base_currency,
            FxRate.quote_currency == quote_currency,
            FxRate.as_of_date <= target_date,
        )
        .order_by(FxRate.as_of_date.desc(), FxRate.fetched_at.desc(), FxRate.source.asc())
        .limit(1)
    ).first()


def get_fx_quote(
    session: Session,
    from_currency: str,
    to_currency: str,
    as_of_date: date,
    *,
    settings: Settings | None = None,
) -> FxQuote:
    """Resolve ``from_currency -> to_currency`` at ``as_of_date``.

    The direct pair is preferred when both directions are equally fresh.  If
    only the inverse pair exists, the quote is inverted and flagged
    ``direct=False``.  Missing rates raise :class:`FXRateError`.
    """
    source = normalise_currency(from_currency)
    target = normalise_currency(to_currency)
    target_date = _as_date(as_of_date)
    settings = settings or get_settings()

    if source == target:
        return FxQuote(
            rate=Decimal(1),
            rate_micros=100_000_000,
            as_of_date=target_date,
            source="identity",
            stale=False,
            direct=True,
        )

    direct_row = _latest_row(session, source, target, target_date)
    inverse_row = _latest_row(session, target, source, target_date)

    use_direct = direct_row is not None and (
        inverse_row is None or direct_row.as_of_date >= inverse_row.as_of_date
    )
    if use_direct:
        assert direct_row is not None
        rate = Decimal(int(direct_row.rate_micros)) / _MICROS
        return FxQuote(
            rate=rate,
            rate_micros=int(direct_row.rate_micros),
            as_of_date=direct_row.as_of_date,
            source=direct_row.source,
            stale=_stale(direct_row.as_of_date, target_date, settings),
            direct=True,
        )

    if inverse_row is None:
        raise FXRateError(
            f"No FX rate available for {source}->{target} on or before {target_date.isoformat()}",
            details={
                "from_currency": source,
                "to_currency": target,
                "as_of_date": target_date.isoformat(),
            },
        )

    with localcontext() as ctx:
        ctx.prec = 38
        # Stored row: 1 target = rate_micros/1e8 source; invert with 38 digits.
        rate = Decimal(1) / (Decimal(int(inverse_row.rate_micros)) / _MICROS)
        rate_micros = int((rate * _MICROS).to_integral_value(rounding=ROUND_HALF_UP))

    return FxQuote(
        rate=rate,
        rate_micros=rate_micros,
        as_of_date=inverse_row.as_of_date,
        source=inverse_row.source,
        stale=_stale(inverse_row.as_of_date, target_date, settings),
        direct=False,
    )


def convert_minor(
    session: Session,
    amount_minor: int,
    from_currency: str,
    to_currency: str,
    as_of_date: date,
    *,
    settings: Settings | None = None,
) -> tuple[int, FxQuote]:
    """Convert integer minor units and return ``(amount_minor, quote)``.

    Stale quotes still convert; the caller must inspect ``quote.stale``.
    """
    if not isinstance(amount_minor, int) or isinstance(amount_minor, bool):
        raise ValueError("amount_minor must be an integer")
    quote = get_fx_quote(session, from_currency, to_currency, as_of_date, settings=settings)
    converted = apply_rate_minor(amount_minor, from_currency, to_currency, quote.rate)
    return converted, quote


def upsert_fx_rate(
    session: Session,
    *,
    base_currency: str,
    quote_currency: str,
    rate_micros: int,
    as_of_date: date,
    source: str,
    fetched_at: datetime | None = None,
) -> FxRate:
    """Insert or update one ``(base, quote, date, source)`` rate row."""
    base = normalise_currency(base_currency)
    quote = normalise_currency(quote_currency)
    if base == quote:
        raise ValueError("FX base and quote currencies must differ")
    if not isinstance(rate_micros, int) or isinstance(rate_micros, bool) or rate_micros <= 0:
        raise ValueError("rate_micros must be a positive integer")
    rate_date = _as_date(as_of_date)
    clean_source = (source or "").strip()
    if not clean_source:
        raise ValueError("FX rate source is required")
    fetched = fetched_at or utcnow()

    def _find() -> FxRate | None:
        return session.scalars(
            select(FxRate).where(
                FxRate.base_currency == base,
                FxRate.quote_currency == quote,
                FxRate.as_of_date == rate_date,
                FxRate.source == clean_source,
            )
        ).first()

    row = _find()
    if row is not None:
        row.rate_micros = int(rate_micros)
        row.fetched_at = fetched
        session.flush()
        return row

    row = FxRate(
        id=new_id(),
        base_currency=base,
        quote_currency=quote,
        rate_micros=int(rate_micros),
        as_of_date=rate_date,
        source=clean_source,
        fetched_at=fetched,
        rounding_rule="HALF_UP",
    )
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
        return row
    except IntegrityError:
        existing = _find()
        if existing is None:
            raise
        existing.rate_micros = int(rate_micros)
        existing.fetched_at = fetched
        session.flush()
        return existing


def latest_rate_date(
    session: Session,
    base_currency: str = "EUR",
    *,
    as_of: date | datetime | str | None = None,
) -> date | None:
    """Latest date on which any rate row involves ``base_currency``.

    ``as_of`` is an optional business-date cap; when supplied, future-dated
    rows are ignored (the business date drives staleness).
    """
    code = normalise_currency(base_currency)
    statement = select(func.max(FxRate.as_of_date)).where(
        or_(FxRate.base_currency == code, FxRate.quote_currency == code)
    )
    if as_of is not None:
        statement = statement.where(FxRate.as_of_date <= _as_date(as_of))
    value = session.scalar(statement)
    return value
