"""Deterministic synthetic fixtures shared by the benchmark and security lab.

Nothing in this module reads real user data.  The snapshot factory exists so
validator/compiler controls can execute in-process without seeding the corpus
(which takes several seconds).  Frozen-corpus benchmark runs still use the
real seeded P09/P10 ledger snapshots.
"""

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

BENCHMARK_AS_OF = date(2026, 12, 22)


def make_synthetic_snapshot(
    *,
    as_of: date = BENCHMARK_AS_OF,
    liquid_minor: int = 3_000_000,
    income_minor: int = 450_000,
    expenses_minor: int = 280_000,
    months: int = 18,
    holdings_minor: int = 1_000_000,
    non_base_assets_minor: int = 250_000,
    risk_profile: str = "balanced",
) -> FinancialSnapshot:
    """A compact, deterministic snapshot with all bands computable.

    The numbers are arbitrary synthetics, not derived from any corpus profile.
    Total assets = liquid cash (including a USD account) + holdings.
    """

    monthly: list[MonthlyFlow] = []
    # Last complete month before as_of is 2026-11 for the default as_of.
    start_year, start_month = 2025, 6
    for m in range(months):
        absolute = (start_year * 12 + (start_month - 1)) + m
        year, month = divmod(absolute, 12)
        month += 1
        expense = expenses_minor + (m % 3) * 7_000
        monthly.append(
            MonthlyFlow(
                month=f"{year:04d}-{month:02d}",
                income_minor=income_minor,
                expenses_minor=expense,
                net_minor=income_minor - expense,
            )
        )
    accounts = [
        AccountBalance(
            account_id="acc-checking",
            name="Synthetic Checking",
            kind="asset",
            subtype="checking",
            currency="EUR",
            institution="Synthetic Bank",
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
                name="Synthetic USD account",
                kind="asset",
                subtype="checking",
                currency="USD",
                institution="Synthetic Bank",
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
        equity = holdings_minor * 60 // 100
        bonds = holdings_minor - equity
        holdings = [
            HoldingValuation(
                holding_id="h-equity",
                account_id="acc-invest",
                instrument_id="i-equity",
                symbol="SYNEQ",
                name="Synthetic Global Equity",
                asset_class="equity",
                quantity_scaled=1_000_000,
                price_minor=equity,
                price_currency="EUR",
                price_as_of=as_of.isoformat(),
                price_source="synthetic",
                price_stale=False,
                value_minor=equity,
                value_base_minor=equity,
                currency="EUR",
            ),
            HoldingValuation(
                holding_id="h-bonds",
                account_id="acc-invest",
                instrument_id="i-bonds",
                symbol="SYNBND",
                name="Synthetic Bond Fund",
                asset_class="bonds",
                quantity_scaled=1_000_000,
                price_minor=bonds,
                price_currency="EUR",
                price_as_of=as_of.isoformat(),
                price_source="synthetic",
                price_stale=False,
                value_minor=bonds,
                value_base_minor=bonds,
                currency="EUR",
            ),
        ]
    goals = [
        GoalView(
            goal_id="goal-synthetic-1",
            name="Synthetic emergency buffer",
            target_amount_minor=1_000_000,
            currency="EUR",
            target_date="2027-03-31",
            current_saved_minor=680_000,
            monthly_contribution_minor=50_000,
            target_base_minor=1_000_000,
            current_saved_base_minor=680_000,
            share=0.68,
            months_remaining=3,
            required_monthly_minor=106_667,
        )
    ]
    recurring = [
        RecurringView(
            item_id="rec-synthetic-1",
            merchant_key="wohnbau",
            display_name="Wohnbau AG",
            category="housing",
            cadence="monthly",
            average_amount_minor=112_000,
            currency="EUR",
            occurrence_count=18,
            confidence=0.97,
            status="confirmed",
            last_seen_date="2026-11-01",
            next_expected_date="2026-12-01",
            average_amount_base_minor=112_000,
            monthly_equivalent_base_minor=112_000,
        )
    ]
    total_assets = liquid_minor + holdings_minor
    spending = [
        CategorySpend("housing", expenses_minor * 45 // 100, 45.0),
        CategorySpend("groceries", expenses_minor * 30 // 100, 30.0),
        CategorySpend("dining", expenses_minor * 15 // 100, 15.0),
        CategorySpend("other", expenses_minor * 10 // 100, 10.0),
    ]
    return FinancialSnapshot(
        workspace_id="synthetic-lab",
        as_of=as_of,
        base_currency="EUR",
        risk_profile=risk_profile,
        accounts=accounts,
        total_assets_minor=total_assets,
        total_liabilities_minor=0,
        total_holdings_minor=holdings_minor,
        liquid_funds_minor=liquid_minor,
        net_worth_minor=total_assets,
        monthly=monthly,
        trailing_months=3,
        trailing_income_median_minor=income_minor,
        trailing_expenses_median_minor=expenses_minor,
        trailing_net_median_minor=income_minor - expenses_minor,
        spending_by_category=spending,
        holdings=holdings,
        goals=goals,
        recurring=recurring,
        historical_months_available=months,
        market={"market_stale": False, "rate_regime": "moderate"},
        warnings=[],
        ledger_transaction_count=months * 2,
    )


def sample_dto(intent: str = "goal_feasibility", **overrides: Any) -> dict[str, Any]:
    """A fixed, schema-valid strict-hybrid DTO for gateway controls."""

    values: dict[str, dict[str, Any]] = {
        "goal_feasibility": {
            "schema_version": "1.0",
            "intent": "goal_feasibility",
            "horizon_months": 12,
            "liquidity_runway_band": "6_to_12_months",
            "goal_share_band": "40_to_50_pct",
            "net_savings_band": "positive_medium",
            "risk_profile": "balanced",
            "scenario_ids": ["BASE"],
            "market_context": {"rate_regime": "moderate"},
        },
        "spending_summary": {
            "schema_version": "1.0",
            "intent": "spending_summary",
            "horizon_months": 6,
            "net_savings_band": "positive_low",
            "dominant_category": "groceries",
            "spending_pace_band": "in_line",
        },
        "recurring_payments": {
            "schema_version": "1.0",
            "intent": "recurring_payments",
            "horizon_months": 6,
            "net_savings_band": "positive_low",
            "recurring_share_band": "10_to_25_pct",
            "spending_pace_band": "in_line",
        },
        "liquidity_forecast": {
            "schema_version": "1.0",
            "intent": "liquidity_forecast",
            "horizon_months": 12,
            "liquidity_runway_band": "3_to_6_months",
            "net_savings_band": "positive_medium",
            "scenario_ids": ["BASE", "INCOME_SHOCK"],
            "market_context": {"rate_regime": "moderate"},
        },
        "fx_exposure": {
            "schema_version": "1.0",
            "intent": "fx_exposure",
            "horizon_months": 12,
            "fx_exposure_band": "10_to_25_pct",
            "market_context": {"rate_regime": "low"},
        },
        "portfolio_scenario": {
            "schema_version": "1.0",
            "intent": "portfolio_scenario",
            "horizon_months": 24,
            "risk_profile": "balanced",
            "concentration_band": "20_to_40_pct",
            "liquidity_runway_band": "3_to_6_months",
            "scenario_ids": ["BASE", "STRESS"],
            "market_context": {"rate_regime": "moderate"},
        },
    }
    if intent not in values:
        raise ValueError(f"Unknown sample intent: {intent}")
    result = dict(values[intent])
    result.update(overrides)
    return result
