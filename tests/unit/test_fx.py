"""FX direction, inverse, staleness and missing-rate behaviour."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from pvcfo.core.errors import FXRateError
from pvcfo.db.models import FxRate
from pvcfo.ledger import fx
from tests.fixtures.ledger.helpers import temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _rate(session, base, quote, micros, day, source="test"):
    return fx.upsert_fx_rate(
        session,
        base_currency=base,
        quote_currency=quote,
        rate_micros=micros,
        as_of_date=day,
        source=source,
    )


def test_same_currency_identity(env):
    with env.session() as session:
        quote = fx.get_fx_quote(session, "EUR", "EUR", date(2026, 12, 22))
        assert quote.rate == Decimal(1)
        assert quote.rate_micros == 100_000_000
        assert quote.direct is True and quote.stale is False
        assert quote.source == "identity"
        amount, returned = fx.convert_minor(session, 12_345, "eur", "EUR", date(2026, 12, 22))
        assert amount == 12_345 and returned.rate == 1


def test_missing_rate_never_falls_back_to_one(env):
    with env.session() as session:
        with pytest.raises(FXRateError) as exc:
            fx.get_fx_quote(session, "USD", "EUR", date(2026, 12, 22))
        assert exc.value.code == "FX_RATE_MISSING"
        assert exc.value.details["from_currency"] == "USD"
        with pytest.raises(FXRateError):
            fx.convert_minor(session, 10_000, "USD", "EUR", date(2026, 12, 22))


def test_direct_and_inverse_quotes(env):
    with env.session() as session:
        _rate(session, "EUR", "USD", 108_000_000, date(2026, 12, 22))
        direct = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 22))
        assert direct.rate == Decimal("1.08")
        assert direct.direct is True and direct.stale is False
        assert direct.source == "test"
        assert direct.rate_micros == 108_000_000

        inverse = fx.get_fx_quote(session, "USD", "EUR", date(2026, 12, 22))
        assert inverse.direct is False
        assert inverse.rate_micros == 92_592_593  # 1/1.08 rounded to micros
        assert abs(inverse.rate - Decimal(1) / Decimal("1.08")) < Decimal("1e-27")
        assert inverse.stale is False
        assert fx.format_rate(inverse.rate) == "0.925925925926"

        converted, quote = fx.convert_minor(session, 108_000, "EUR", "USD", date(2026, 12, 22))
        assert converted == 116_640 and quote.direct is True
        back, _ = fx.convert_minor(session, 116_640, "USD", "EUR", date(2026, 12, 22))
        assert abs(back - 108_000) <= 1
        session.commit()


def test_upsert_updates_existing_and_latest_date(env):
    with env.session() as session:
        first = _rate(session, "EUR", "USD", 105_000_000, date(2026, 12, 20))
        second = _rate(session, "EUR", "USD", 108_000_000, date(2026, 12, 22))
        updated = _rate(session, "EUR", "USD", 109_000_000, date(2026, 12, 22))
        assert updated.id == second.id
        rows = session.scalars(select(FxRate)).all()
        assert len(rows) == 2
        assert first.rate_micros == 105_000_000
        assert updated.rate_micros == 109_000_000
        _rate(session, "EUR", "GBP", 85_000_000, date(2026, 12, 21))
        _rate(session, "USD", "GBP", 79_000_000, date(2026, 12, 23))
        assert fx.latest_rate_date(session, "EUR") == date(2026, 12, 22)
        assert fx.latest_rate_date(session, "USD") == date(2026, 12, 23)
        assert fx.latest_rate_date(session, "CHF") is None
        with pytest.raises(ValueError):
            _rate(session, "EUR", "EUR", 100_000_000, date(2026, 12, 22))
        with pytest.raises(ValueError):
            _rate(session, "EUR", "USD", 0, date(2026, 12, 22))
        session.commit()


def test_staleness_boundary_uses_rounded_up_days(env):
    with env.session() as session:
        _rate(session, "EUR", "USD", 108_000_000, date(2026, 12, 18))
        # 4 days old > ceil(72/24)=3 -> stale.
        stale = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 22))
        assert stale.stale is True
        # 3 days old is exactly the threshold and therefore fresh.
        fresh = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 21))
        assert fresh.stale is False
        # 1 day old with a 24h threshold: 1 day is fresh, 2 days stale.
        short = env.settings.model_copy(update={"market_stale_hours": 24})
        assert fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 19), settings=short).stale is False
        assert fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 20), settings=short).stale is True
        # Conversion still happens for stale quotes, with explicit flags.
        amount, quote = fx.convert_minor(session, 100_000, "EUR", "USD", date(2026, 12, 22))
        assert amount == 108_000 and quote.stale is True
        session.commit()


def test_latest_quote_wins_across_direct_and_inverse(env):
    with env.session() as session:
        _rate(session, "EUR", "USD", 100_000_000, date(2026, 12, 1))
        _rate(session, "USD", "EUR", 80_000_000, date(2026, 12, 20))  # 1 USD = 0.8 EUR
        quote = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 22))
        assert quote.direct is False
        assert quote.as_of_date == date(2026, 12, 20)
        assert quote.rate == Decimal("1.25")
        # A direct quote on the same date wins the tie.
        _rate(session, "EUR", "USD", 120_000_000, date(2026, 12, 20))
        tied = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 22))
        assert tied.direct is True and tied.rate == Decimal("1.2")
        session.commit()


def test_quote_respects_as_of_and_history(env):
    with env.session() as session:
        _rate(session, "EUR", "USD", 100_000_000, date(2026, 12, 1))
        _rate(session, "EUR", "USD", 120_000_000, date(2026, 12, 25))
        before = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 10))
        # Only the 2026-12-01 row is visible on 2026-12-10.
        assert before.rate == Decimal("1")
        assert before.as_of_date == date(2026, 12, 1)
        after = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 25))
        assert after.rate == Decimal("1.2")
        exact = fx.get_fx_quote(session, "EUR", "USD", date(2026, 12, 1))
        assert exact.rate == Decimal("1")
