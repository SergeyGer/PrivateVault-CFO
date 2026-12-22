"""Shared test helpers (synthetic snapshot factory, etc.)."""

from __future__ import annotations

from datetime import date
from typing import Any

from pvcfo.ledger.types import (
    AccountBalance,
    CategorySpend,
    FinancialSnapshot,
    GoalView,
    HoldingValuation,
    MonthlyFlow,
    RecurringView,
)


def make_snapshot(
    *,
    as_of: date = date(2026, 12, 22),
    liquid_minor: int = 3_000_000,
    income_minor: int = 450_000,
    expenses_minor: int = 280_000,
    months: int = 12,
    holdings_minor: int = 0,
    total_assets_minor: int | None = None,
    risk_profile: str = "conservative",
    market: dict[str, Any] | None = None,
    goals: list[GoalView] | None = None,
    recurring: list[RecurringView] | None = None,
    non_base_assets_minor: int = 0,
    extra_assets_minor: int = 0,
    liabilities_minor: int = 0,
    spending: list[CategorySpend] | None = None,
    history_months: int | None = None,
) -> FinancialSnapshot:
    monthly = [
        MonthlyFlow(
            month=f"{2026 + (m // 12):04d}-{(m % 12) + 1:02d}",
            income_minor=income_minor,
            expenses_minor=expenses_minor,
            net_minor=income_minor - expenses_minor,
        )
        for m in range(0, months)
    ]
    accounts: list[AccountBalance] = [
        AccountBalance(
            account_id="acc-checking",
            name="Checking",
            kind="asset",
            subtype="checking",
            currency="EUR",
            institution="Test Bank",
            asset_class="cash",
            is_liability=False,
            identifier_masked="DE00 •••• •••• 0000",
            balance_minor=liquid_minor - non_base_assets_minor,
            base_balance_minor=liquid_minor - non_base_assets_minor,
            amount_owed_base_minor=0,
        )
    ]
    if non_base_assets_minor:
        accounts.append(
            AccountBalance(
                account_id="acc-fx",
                name="FX account",
                kind="asset",
                subtype="checking",
                currency="USD",
                institution="Test Bank",
                asset_class="cash",
                is_liability=False,
                identifier_masked="US00 •••• •••• 0000",
                balance_minor=non_base_assets_minor,
                base_balance_minor=non_base_assets_minor,
                fx_rate="1",
                fx_date=as_of.isoformat(),
                fx_stale=False,
                amount_owed_base_minor=0,
            )
        )
    holdings: list[HoldingValuation] = []
    if holdings_minor:
        holdings = [
            HoldingValuation(
                holding_id="h1",
                account_id="acc-invest",
                instrument_id="i1",
                symbol="TESTX",
                name="Test Equity Fund",
                asset_class="equity",
                quantity_scaled=1_000_000,
                price_minor=holdings_minor,
                price_currency="EUR",
                price_as_of=as_of.isoformat(),
                price_source="synthetic",
                price_stale=False,
                value_minor=holdings_minor,
                value_base_minor=holdings_minor,
                currency="EUR",
            )
        ]
    assets = total_assets_minor if total_assets_minor is not None else liquid_minor + holdings_minor + extra_assets_minor
    if total_assets_minor is None and liabilities_minor:
        assets = liquid_minor + holdings_minor + extra_assets_minor
    if spending is None:
        spending = [
            CategorySpend("housing", expenses_minor * 40 // 100, 40.0),
            CategorySpend("groceries", expenses_minor * 30 // 100, 30.0),
            CategorySpend("dining", expenses_minor * 20 // 100, 20.0),
            CategorySpend("other", expenses_minor * 10 // 100, 10.0),
        ]
    return FinancialSnapshot(
        workspace_id="default",
        as_of=as_of,
        base_currency="EUR",
        risk_profile=risk_profile,
        accounts=accounts,
        total_assets_minor=assets,
        total_liabilities_minor=liabilities_minor,
        total_holdings_minor=holdings_minor,
        liquid_funds_minor=liquid_minor,
        net_worth_minor=assets - liabilities_minor,
        monthly=monthly,
        trailing_months=3,
        trailing_income_median_minor=income_minor,
        trailing_expenses_median_minor=expenses_minor,
        trailing_net_median_minor=income_minor - expenses_minor,
        spending_by_category=spending,
        holdings=holdings,
        goals=goals or [],
        recurring=recurring or [],
        historical_months_available=history_months if history_months is not None else months,
        market=market if market is not None else {"rate_regime": "moderate", "market_stale": False},
        warnings=[],
        ledger_transaction_count=months * 2,
    )
