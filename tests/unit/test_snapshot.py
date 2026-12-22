"""Financial snapshot contract tests: totals, flows, holdings, goals, digest."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime

import pytest

from pvcfo.db.models import (
    Goal,
    Holding,
    Instrument,
    MarketSnapshot,
    Price,
    RecurringItem,
)
from pvcfo.engine import oracle
from pvcfo.engine.recurring import confirm_recurring, dismiss_recurring, refresh_recurring_items
from pvcfo.ledger import service
from pvcfo.ledger.fx import upsert_fx_rate
from pvcfo.ledger.snapshot import build_financial_snapshot
from tests.fixtures.ledger.helpers import count_rows, make_account, post, temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _build(env, session, as_of="2026-12-22", **kwargs):
    return build_financial_snapshot(session, env.workspace_id, as_of=as_of, **kwargs)


def test_empty_snapshot_is_stable_and_well_formed(env):
    with env.session() as session:
        first = _build(env, session)
        second = _build(env, session)
        assert first.digest == second.digest
        assert first.total_assets_minor == first.total_liabilities_minor == 0
        assert first.net_worth_minor == 0 and first.liquid_funds_minor == 0
        assert first.accounts == [] and first.holdings == []
        assert first.goals == [] and first.recurring == []
        assert len(first.monthly) == 12
        assert all(flow.income_minor == 0 and flow.expenses_minor == 0 for flow in first.monthly)
        assert first.historical_months_available == 0
        assert first.ledger_transaction_count == 0
        assert set(first.market) == {
            "snapshot_date",
            "snapshot_fetched_at",
            "market_stale",
            "policy_rate_percent",
            "rate_regime",
            "fx_latest_date",
            "fx_stale",
        }
        assert first.market["market_stale"] is True
        assert first.market["fx_stale"] is True
        assert first.market["rate_regime"] is None
        assert "no_market_snapshot" in first.warnings
        assert "fx_rates_missing" in first.warnings
        assert oracle.snapshot_violations(first) == []
        # On-the-fly recurring detection must not create rows.
        assert count_rows(session, RecurringItem) == 0
    with env.session() as session:
        third = _build(env, session)
        assert third.digest == first.digest


def test_digest_ignores_warnings_and_changes_with_data(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        post(session, env.workspace_id, account, date(2026, 11, 5), -1_000, "groceries", reference="A")
        baseline = _build(env, session)
        assert replace(baseline, warnings=["different"]).digest == baseline.digest
        assert "warnings" not in baseline.to_dict(include_warnings=False)
        assert baseline.to_dict()["as_of"] == "2026-12-22"
        assert service is not None  # keep import meaningful for linters
        post(session, env.workspace_id, account, date(2026, 11, 6), -2_000, "groceries", reference="B")
        changed = _build(env, session)
        assert changed.digest != baseline.digest


def test_monthly_trailing_medians_and_spending_categories(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        entries = [
            (date(2026, 9, 5), 400_000, "salary", "Sep salary"),
            (date(2026, 9, 10), -20_000, "groceries", "Sep groceries"),
            (date(2026, 10, 5), 420_000, "salary", "Oct salary"),
            (date(2026, 10, 10), -22_000, "groceries", "Oct groceries"),
            (date(2026, 10, 12), -8_000, "dining", "Oct dining"),
            (date(2026, 11, 5), 440_000, "salary", "Nov salary"),
            (date(2026, 11, 12), -10_000, "dining", "Nov dining"),
        ]
        for booking, amount, category, reference in entries:
            post(
                session, env.workspace_id, account, booking, amount, category,
                reference=reference, description=reference,
            )
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        assert [flow.month for flow in snapshot.monthly[:1]] == ["2025-12"]
        assert [flow.month for flow in snapshot.monthly[-3:]] == ["2026-09", "2026-10", "2026-11"]
        sep, october, november = snapshot.monthly[-3:]
        assert (sep.income_minor, sep.expenses_minor, sep.net_minor) == (400_000, 20_000, 380_000)
        assert (october.income_minor, october.expenses_minor, october.net_minor) == (420_000, 30_000, 390_000)
        assert (november.income_minor, november.expenses_minor, november.net_minor) == (440_000, 10_000, 430_000)
        assert snapshot.trailing_income_median_minor == 420_000
        assert snapshot.trailing_expenses_median_minor == 20_000
        assert snapshot.trailing_net_median_minor == 390_000
        assert snapshot.historical_months_available == 3
        by_category = {row.category: row for row in snapshot.spending_by_category}
        assert by_category["groceries"].amount_minor == 42_000
        assert by_category["dining"].amount_minor == 18_000
        assert by_category["groceries"].share_pct == 70.0
        assert by_category["dining"].share_pct == 30.0
        assert [row.category for row in snapshot.spending_by_category] == ["groceries", "dining"]
        assert oracle.snapshot_violations(snapshot) == []


def test_account_liability_totals_and_currency_conversion(env):
    with env.session() as session:
        eur = make_account(session, env.workspace_id, name="Giro EUR")
        usd = make_account(session, env.workspace_id, name="Giro USD", currency="USD")
        card = make_account(
            session, env.workspace_id, name="Karte", kind="liability", subtype="credit_card", currency="EUR"
        )
        service.post_opening_balance(session, env.workspace_id, account=eur, amount_minor=100_000, as_of_date=date(2026, 10, 1))
        service.post_opening_balance(session, env.workspace_id, account=usd, amount_minor=100_000, as_of_date=date(2026, 10, 1))
        service.post_opening_balance(session, env.workspace_id, account=card, amount_minor=-30_000, as_of_date=date(2026, 10, 1))
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=108_000_000,
            as_of_date=date(2026, 12, 22), source="test",
        )
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        accounts = {account.name: account for account in snapshot.accounts}
        assert accounts["Giro EUR"].balance_minor == 100_000
        assert accounts["Giro EUR"].base_balance_minor == 100_000
        assert accounts["Giro EUR"].fx_rate == "1"
        assert accounts["Giro USD"].balance_minor == 100_000
        assert accounts["Giro USD"].base_balance_minor == 92_593  # 1000 USD / 1.08
        assert accounts["Giro USD"].fx_date == "2026-12-22"
        assert accounts["Giro USD"].fx_stale is False
        assert accounts["Karte"].balance_minor == -30_000
        assert accounts["Karte"].amount_owed_base_minor == 30_000
        assert accounts["Karte"].fx_rate == "1"
        assert snapshot.total_assets_minor == 192_593
        assert snapshot.total_liabilities_minor == 30_000
        assert snapshot.net_worth_minor == 162_593
        assert snapshot.liquid_funds_minor == 192_593
        assert [a.name for a in snapshot.accounts] == sorted(
            [a.name for a in snapshot.accounts], key=lambda n: (accounts[n].kind, n)
        )


def test_missing_fx_is_explicit_and_graceful(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id, name="USD", currency="USD")
        service.post_opening_balance(session, env.workspace_id, account=account, amount_minor=100_000, as_of_date=date(2026, 10, 1))
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        row = snapshot.accounts[0]
        assert row.balance_minor == 100_000
        assert row.base_balance_minor == 0
        assert row.fx_rate is None and row.fx_stale is True
        assert snapshot.total_assets_minor == 0
        assert any(w.startswith("fx_missing:USD->EUR:2026-12-22") for w in snapshot.warnings)
        assert "fx_rates_missing" in snapshot.warnings
        assert oracle.snapshot_violations(snapshot) == []


def _add_holding(session, env, account, symbol, *, quantity, price, price_currency="EUR", price_date=date(2026, 12, 22), asset_class="equity", price_source="test", is_stale=False):
    instrument = Instrument(
        id=f"inst-{symbol}",
        workspace_id=env.workspace_id,
        symbol=symbol,
        name=f"{symbol} Name",
        asset_class=asset_class,
        currency=price_currency,
    )
    session.add(instrument)
    session.flush()
    holding = Holding(
        id=f"hold-{symbol}",
        workspace_id=env.workspace_id,
        account_id=account.id,
        instrument_id=instrument.id,
        quantity_scaled=quantity,
        as_of_date=date(2026, 11, 30),
        source="test",
    )
    session.add(holding)
    if price is not None:
        session.add(
            Price(
                id=f"price-{symbol}-{price_date.isoformat()}",
                workspace_id=env.workspace_id,
                instrument_id=instrument.id,
                as_of_date=price_date,
                price_minor=price,
                quote_currency=price_currency,
                source=price_source,
                is_stale=is_stale,
            )
        )
    session.flush()
    return instrument, holding


def test_holdings_valuation_latest_snapshot_price_and_missing_price(env):
    with env.session() as session:
        investment = make_account(
            session, env.workspace_id, name="Depot", subtype="investment", asset_class="equity"
        )
        _add_holding(
            session, env, investment, "ACME", quantity=2_500_000, price=9_000,
            price_date=date(2026, 12, 1),
        )
        # Later price and later holding snapshot must win.
        session.add(
            Price(
                id="price-ACME-new",
                workspace_id=env.workspace_id,
                instrument_id="inst-ACME",
                as_of_date=date(2026, 12, 22),
                price_minor=10_000,
                quote_currency="EUR",
                source="test",
            )
        )
        session.add(
            Holding(
                id="hold-ACME-new",
                workspace_id=env.workspace_id,
                account_id=investment.id,
                instrument_id="inst-ACME",
                quantity_scaled=3_000_000,
                as_of_date=date(2026, 12, 15),
                source="test",
            )
        )
        # Missing price -> excluded and flagged.
        _add_holding(session, env, investment, "NOPRICE", quantity=1_000_000, price=None)
        # Stale dated price (and explicit is_stale flag) -> price_stale true.
        _add_holding(
            session, env, investment, "OLD", quantity=1_000_000, price=5_000,
            price_date=date(2026, 12, 10),
        )
        _add_holding(
            session, env, investment, "FLAGGED", quantity=1_000_000, price=2_000,
            price_date=date(2026, 12, 22), is_stale=True,
        )
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        holdings = {h.symbol: h for h in snapshot.holdings}
        assert set(holdings) == {"ACME", "OLD", "FLAGGED"}
        acme = holdings["ACME"]
        assert acme.quantity_scaled == 3_000_000
        assert acme.price_minor == 10_000
        assert acme.value_minor == 30_000  # 3.0 units * 100.00
        assert acme.value_base_minor == 30_000
        assert acme.price_as_of == "2026-12-22" and acme.price_source == "test"
        assert acme.price_stale is False
        assert holdings["OLD"].price_stale is True
        assert holdings["FLAGGED"].price_stale is True
        assert snapshot.total_holdings_minor == 30_000 + 5_000 + 2_000
        assert snapshot.total_assets_minor == snapshot.total_holdings_minor
        assert "holding_price_missing:NOPRICE" in snapshot.warnings
        assert oracle.snapshot_violations(snapshot) == []


def test_holdings_currency_conversion(env):
    with env.session() as session:
        investment = make_account(session, env.workspace_id, name="Depot USD", subtype="brokerage", currency="USD")
        _add_holding(
            session, env, investment, "USDEQ", quantity=2_000_000, price=10_000,
            price_currency="USD", asset_class="equity",
        )
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=125_000_000,
            as_of_date=date(2026, 12, 22), source="test",
        )
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        holding = snapshot.holdings[0]
        assert holding.value_minor == 20_000  # 2 units * 100 USD
        assert holding.value_base_minor == 16_000  # 200 USD / 1.25
        assert holding.fx_rate == "0.8" and holding.fx_stale is False


def test_multi_currency_income_expense_uses_booking_date_rate(env):
    with env.session() as session:
        usd = make_account(session, env.workspace_id, name="USD", currency="USD")
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=125_000_000,
            as_of_date=date(2026, 11, 1), source="test",
        )
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=160_000_000,
            as_of_date=date(2026, 11, 15), source="test",
        )
        post(session, env.workspace_id, usd, date(2026, 11, 10), 100_000, "salary", reference="INC")
        post(session, env.workspace_id, usd, date(2026, 11, 20), -10_000, "groceries", reference="EXP")
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        november = snapshot.monthly[-1]
        assert november.month == "2026-11"
        assert november.income_minor == 80_000  # 1000 USD / 1.25
        assert november.expenses_minor == 6_250  # 100 USD / 1.60
        assert snapshot.accounts[0].base_balance_minor == 56_250  # 900 USD at latest rate 1.60
        assert snapshot.accounts[0].fx_date == "2026-11-15"


def test_goals_progress_and_required_monthly(env):
    with env.session() as session:
        session.add(
            Goal(
                id="goal-1", workspace_id=env.workspace_id, name="House", target_amount_minor=1_800_000,
                currency="EUR", target_date=date(2028, 6, 30), current_saved_minor=300_000,
                monthly_contribution_minor=50_000,
            )
        )
        session.add(
            Goal(
                id="goal-2", workspace_id=env.workspace_id, name="Emergency", target_amount_minor=0,
                currency="EUR", target_date=date(2027, 1, 1), current_saved_minor=10_000,
                monthly_contribution_minor=1_000,
            )
        )
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        goals = {goal.goal_id: goal for goal in snapshot.goals}
        first, second = goals["goal-1"], goals["goal-2"]
        assert [goal.goal_id for goal in snapshot.goals] == ["goal-2", "goal-1"]
        assert first.months_remaining == 18
        assert first.share == pytest.approx(300_000 / 1_800_000, abs=1e-6)
        assert first.target_base_minor == 1_800_000
        assert first.current_saved_base_minor == 300_000
        assert first.required_monthly_minor == -(-1_500_000 // 18)
        assert second.target_base_minor == 0
        assert second.share == 0.0 and second.required_monthly_minor == 0


def test_market_staleness_rate_regime_and_fx_freshness(env):
    with env.session() as session:
        upsert_fx_rate(
            session, base_currency="EUR", quote_currency="USD", rate_micros=108_000_000,
            as_of_date=date(2026, 12, 22), source="test",
        )
        session.add(
            MarketSnapshot(
                id="market-1", provider="fixture", base_currency="EUR",
                effective_date=date(2026, 12, 22), fetched_at=datetime(2026, 12, 22, 8, 0, 0),
                payload={"policy_rate_percent": 2.15}, digest="digest",
            )
        )
        session.commit()
        fresh = _build(env, session)
        assert fresh.market["snapshot_date"] == "2026-12-22"
        assert fresh.market["snapshot_fetched_at"] == "2026-12-22T08:00:00"
        assert fresh.market["market_stale"] is False
        assert fresh.market["policy_rate_percent"] == 2.15
        assert fresh.market["rate_regime"] == "moderate"
        assert fresh.market["fx_latest_date"] == "2026-12-22"
        assert fresh.market["fx_stale"] is False
        stale = _build(env, session, as_of="2026-12-27")
        assert stale.market["market_stale"] is True
        assert stale.market["fx_stale"] is True
        assert "market_snapshot_stale" in stale.warnings
        assert "fx_rates_stale" in stale.warnings
        # Newer snapshot with a low policy rate and then a high one.
        session.add(
            MarketSnapshot(
                id="market-2", provider="fixture", base_currency="EUR",
                effective_date=date(2026, 12, 23), fetched_at=datetime(2026, 12, 23, 8, 0, 0),
                payload={"policy_rate_percent": 0.5}, digest="digest2",
            )
        )
        session.add(
            MarketSnapshot(
                id="market-3", provider="fixture", base_currency="EUR",
                effective_date=date(2026, 12, 24), fetched_at=datetime(2026, 12, 24, 8, 0, 0),
                payload={"policy_rate_percent": 3.5}, digest="digest3",
            )
        )
        session.commit()
        assert _build(env, session, as_of="2026-12-23").market["rate_regime"] == "low"
        assert _build(env, session, as_of="2026-12-24").market["rate_regime"] == "high"


def test_recurring_on_the_fly_then_refresh_preserves_status(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        for month in (9, 10, 11):
            post(
                session, env.workspace_id, account, date(2026, month, 15), -1_499, "subscriptions",
                counterparty_name="Streamly", description="Abo", reference=f"STREAM-{month}",
                external_tx_id=f"STREAM-{month}",
            )
        session.commit()
    with env.session() as session:
        snapshot = _build(env, session)
        assert len(snapshot.recurring) == 1
        item = snapshot.recurring[0]
        assert item.merchant_key == "streamly"
        assert item.cadence == "monthly"
        assert item.occurrence_count == 3
        assert item.status == "suspected"
        assert item.item_id is not None
        assert item.average_amount_minor == 1_499
        assert count_rows(session, RecurringItem) == 0
        first_digest = snapshot.digest
        session.commit()

    with env.session() as session:
        items = refresh_recurring_items(session, env.workspace_id, "2026-12-22")
        assert len(items) == 1 and items[0].id == item.item_id
        confirm_recurring(session, env.workspace_id, items[0].id)
        session.commit()
    with env.session() as session:
        confirmed = _build(env, session)
        assert confirmed.recurring[0].status == "confirmed"
        assert confirmed.recurring[0].item_id == item.item_id
        # Snapshot refresh preserved the user status.
        stored = session.get(RecurringItem, item.item_id)
        assert stored.status == "confirmed"
        dismiss_recurring(session, env.workspace_id, item.item_id)
        session.commit()
    with env.session() as session:
        dismissed = _build(env, session)
        assert dismissed.recurring[0].status == "dismissed"
    assert first_digest != confirmed.digest


def test_snapshot_handles_thousands_of_transactions(env):
    with env.session() as session:
        account = make_account(session, env.workspace_id)
        for index in range(3_100):
            month = (index % 11) + 1
            day = (index % 27) + 1
            post(
                session, env.workspace_id, account, date(2026, month, day), -1_000 - (index % 500),
                "groceries", reference=f"BULK-{index}", counterparty_name="Rheinmarkt",
            )
            if index % 10 == 0:
                session.flush()
        session.commit()
    with env.session() as session:
        first = _build(env, session)
        second = _build(env, session)
        assert first.ledger_transaction_count == 3_100
        assert first.digest == second.digest
        assert len(first.monthly) == 12
        assert first.historical_months_available == 11
        assert first.trailing_expenses_median_minor != 0
        assert first.monthly[-1].expenses_minor > 0
        assert oracle.snapshot_violations(first) == []
