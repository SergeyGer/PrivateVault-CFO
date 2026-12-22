"""Portfolio valuation, allocation, FX exposure, concentration and target amounts."""

from __future__ import annotations

from datetime import date

import pytest

from pvcfo.db.models import Holding, Instrument, Price
from pvcfo.engine import portfolio
from pvcfo.ledger.types import AccountBalance, FinancialSnapshot, HoldingValuation
from tests.fixtures.ledger.helpers import make_account, temp_env


@pytest.fixture
def env(tmp_path):
    with temp_env(tmp_path) as environment:
        yield environment


def _account(
    account_id, kind="asset", subtype="checking", currency="EUR", balance=0, base=None, owed=0
):
    base_balance = balance if base is None else base
    return AccountBalance(
        account_id=account_id,
        name=account_id,
        kind=kind,
        subtype=subtype,
        currency=currency,
        institution=None,
        asset_class=None,
        is_liability=kind == "liability",
        identifier_masked=None,
        balance_minor=balance,
        base_balance_minor=base_balance,
        amount_owed_base_minor=owed,
    )


def _holding(symbol, value_base, asset_class="equity", price_currency="EUR", value=None):
    price = 100 if value is None else value
    return HoldingValuation(
        holding_id=f"h-{symbol}",
        account_id="inv",
        instrument_id=f"i-{symbol}",
        symbol=symbol,
        name=symbol,
        asset_class=asset_class,
        quantity_scaled=1_000_000,
        price_minor=price,
        price_currency=price_currency,
        price_as_of="2026-12-22",
        price_source="test",
        price_stale=False,
        value_minor=value_base if value is None else value,
        value_base_minor=value_base,
    )


def _snapshot(accounts, holdings):
    assets = sum(a.base_balance_minor for a in accounts if a.kind == "asset") + sum(
        h.value_base_minor for h in holdings
    )
    liabilities = -sum(a.base_balance_minor for a in accounts if a.kind == "liability")
    liquid = sum(
        a.base_balance_minor
        for a in accounts
        if a.kind == "asset" and a.subtype in {"checking", "savings", "cash"}
    )
    return FinancialSnapshot(
        workspace_id="default",
        as_of=date(2026, 12, 22),
        base_currency="EUR",
        risk_profile="balanced",
        accounts=accounts,
        total_assets_minor=assets,
        total_liabilities_minor=liabilities,
        total_holdings_minor=sum(h.value_base_minor for h in holdings),
        liquid_funds_minor=liquid,
        net_worth_minor=assets - liabilities,
        holdings=holdings,
    )


def test_allocation_breakdown_sums_to_total_assets():
    accounts = [
        _account("cash1", subtype="checking", balance=100_000),
        _account("cash2", subtype="savings", balance=50_000),
        _account("property", subtype="other", balance=200_000),
        _account("loan", kind="liability", subtype="loan", balance=-80_000, owed=80_000),
    ]
    holdings = [
        _holding("EQ", 60_000, "equity"),
        _holding("BOND", 30_000, "bonds"),
        _holding("CRYPTO", 10_000, "crypto"),
    ]
    snapshot = _snapshot(accounts, holdings)
    allocation = portfolio.allocation_breakdown(snapshot)
    assert [row["asset_class"] for row in allocation] == ["cash", "equity", "bonds", "other"]
    values = {row["asset_class"]: row["value_minor"] for row in allocation}
    assert values == {"cash": 150_000, "equity": 60_000, "bonds": 30_000, "other": 210_000}
    assert sum(values.values()) == snapshot.total_assets_minor == 450_000
    assert {row["asset_class"]: row["share_pct"] for row in allocation}["cash"] == pytest.approx(33.33, abs=0.01)
    assert snapshot.total_liabilities_minor == 80_000
    empty = _snapshot([], [])
    assert portfolio.allocation_breakdown(empty) == []


def test_allocation_by_asset_class_and_fx_exposure():
    accounts = [
        _account("eur", subtype="checking", balance=120_000),
        _account("usd", subtype="checking", currency="USD", balance=100_000, base=80_000),
    ]
    holdings = [
        _holding("USD-EQ", 40_000, "equity", price_currency="USD"),
        _holding("EUR-EQ", 60_000, "equity", price_currency="EUR"),
        _holding("EUR-BOND", 20_000, "bonds", price_currency="EUR"),
    ]
    snapshot = _snapshot(accounts, holdings)
    exposure = portfolio.fx_exposure(snapshot)
    assert exposure["non_base_assets_minor"] == 120_000
    assert exposure["total_assets_minor"] == 320_000
    assert exposure["share"] == pytest.approx(0.375)
    assert exposure["fx_exposure_pct"] == pytest.approx(37.5)
    assert exposure["by_currency"] == [{"currency": "USD", "value_base_minor": 120_000}]
    by_class = portfolio.allocation_by_asset_class(snapshot)
    assert by_class[0] == {
        "asset_class": "equity",
        "value_minor": 100_000,
        "share_pct": pytest.approx(83.33, abs=0.01),
        "share": pytest.approx(0.833333, abs=1e-5),
    }
    assert by_class[1]["asset_class"] == "bonds"
    assert by_class[1]["value_minor"] == 20_000


def test_concentration():
    holdings = [
        _holding("BIG", 60_000),
        _holding("MID", 30_000),
        _holding("SMALL", 10_000),
    ]
    snapshot = _snapshot([], holdings)
    result = portfolio.concentration(snapshot)
    assert result["largest_symbol"] == "BIG"
    assert result["largest_holding_minor"] == 60_000
    assert result["total_holdings_minor"] == 100_000
    assert result["share"] == pytest.approx(0.6)
    assert result["concentration_pct"] == pytest.approx(60.0)
    assert result["holding_count"] == 3
    empty = portfolio.concentration(_snapshot([], []))
    assert empty["largest_symbol"] is None and empty["holding_count"] == 0


def test_target_allocation_amounts_normalises_and_conserves_total():
    assert portfolio.target_allocation_amounts(
        100_000, {"equity": 0.6, "bonds": 0.3, "cash": 0.1}
    ) == {"bonds": 30_000, "cash": 10_000, "equity": 60_000}
    assert portfolio.target_allocation_amounts(
        100_000, {"equity": 60, "bonds": 30, "cash": 10}
    ) == {"bonds": 30_000, "cash": 10_000, "equity": 60_000}
    thirds = portfolio.target_allocation_amounts(100, {"a": 1, "b": 1, "c": 1})
    assert sum(thirds.values()) == 100
    assert sorted(thirds.values()) == [33, 33, 34]
    assert portfolio.target_allocation_amounts(100_000, {"equity": 1}) == {"equity": 100_000}
    with pytest.raises(ValueError):
        portfolio.target_allocation_amounts(100, {"equity": -1, "cash": 2})
    with pytest.raises(ValueError):
        portfolio.target_allocation_amounts(100, {"equity": 0})
    with pytest.raises(ValueError):
        portfolio.target_allocation_amounts(-1, {"equity": 1})


def test_value_position_and_quantity_scaling():
    assert portfolio.value_position(2_500_000, 10_000) == 25_000
    assert portfolio.position_valuation is portfolio.value_position
    assert portfolio.value_position(1, 1) == 0
    assert portfolio.value_position(500_000, 1) == 1  # 0.5 rounds half-up
    assert portfolio.build_portfolio_view is not None


def test_build_portfolio_view_from_database(env):
    with env.session() as session:
        checking = make_account(session, env.workspace_id, name="Giro")
        investment = make_account(
            session, env.workspace_id, name="Depot", subtype="investment", asset_class="equity"
        )
        from pvcfo.ledger import service

        service.post_opening_balance(
            session, env.workspace_id, account=checking, amount_minor=100_000,
            as_of_date=date(2026, 10, 1),
        )
        session.add(
            Instrument(
                id="inst-eq", workspace_id=env.workspace_id, symbol="ACME", name="Acme AG",
                asset_class="equity", currency="EUR",
            )
        )
        session.flush()
        session.add(
            Holding(
                id="hold-eq", workspace_id=env.workspace_id, account_id=investment.id,
                instrument_id="inst-eq", quantity_scaled=2_500_000, as_of_date=date(2026, 11, 30),
                source="test",
            )
        )
        session.add(
            Price(
                id="price-eq", workspace_id=env.workspace_id, instrument_id="inst-eq",
                as_of_date=date(2026, 12, 22), price_minor=10_000, quote_currency="EUR",
                source="test",
            )
        )
        session.commit()
    with env.session() as session:
        view = portfolio.build_portfolio_view(
            session, env.workspace_id, as_of="2026-12-22",
            targets={"equity": 0.6, "cash": 0.4},
        )
        assert view["as_of"] == "2026-12-22" and view["base_currency"] == "EUR"
        assert view["total_holdings_minor"] == 25_000
        assert view["total_assets_minor"] == 125_000
        assert view["liquid_funds_minor"] == 100_000
        assert view["holding_count"] == 1
        holding = view["holdings"][0]
        assert holding["symbol"] == "ACME" and holding["quantity"] == "2.5"
        assert holding["value_minor"] == 25_000 and holding["value_base_minor"] == 25_000
        assert holding["account_name"] == "Depot"
        assert view["instruments"][0] == {
            "id": "inst-eq", "symbol": "ACME", "name": "Acme AG",
            "asset_class": "equity", "currency": "EUR",
        }
        assert view["prices"][0]["price_minor"] == 10_000
        assert view["prices"][0]["quote_currency"] == "EUR"
        allocation = {row["asset_class"]: row for row in view["allocation"]}
        assert allocation["cash"]["value_minor"] == 100_000
        assert allocation["equity"]["value_minor"] == 25_000
        assert view["allocation_by_asset_class"][0]["asset_class"] == "equity"
        assert view["concentration"]["largest_symbol"] == "ACME"
        assert view["target_allocation"]["amounts_minor"] == {"cash": 50_000, "equity": 75_000}
        assert view["target_allocation"]["weights"] == {"cash": 0.4, "equity": 0.6}
        assert view["target_allocation"] is not None
        assert view["fx_exposure"]["non_base_assets_minor"] == 0
        assert view["warnings"]


def test_build_portfolio_view_empty_database(env):
    with env.session() as session:
        view = portfolio.build_portfolio_view(session, env.workspace_id, as_of="2026-12-22")
        assert view["holdings"] == [] and view["instruments"] == [] and view["prices"] == []
        assert view["allocation"] == [] and view["allocation_by_asset_class"] == []
        assert view["target_allocation"] is None
        assert view["concentration"]["holding_count"] == 0
        assert view["fx_exposure"]["non_base_assets_minor"] == 0
        assert view["warnings"]
