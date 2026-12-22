"""Deterministic local answers for typed intents (FR-10, NFR-01).

Every number is computed from the local ledger snapshot (and, for category
breakdowns, directly from reconciled transactions).  Retrieval evidence and
cloud proposals only add explanation; they can never change these numbers.
The optional local LLM is not used here: default answers are rule-based so they
remain available when any model is unavailable.
"""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from pvcfo.config import Settings, get_settings
from pvcfo.core.categories import category_type, label_for
from pvcfo.core.money import format_minor
from pvcfo.core.timeutil import parse_date, rolling_window_months
from pvcfo.ledger.types import FinancialSnapshot
from pvcfo.privacy.compiler import _recurring_monthly_base, compute_bands

TAX_ASSUMPTION = "Taxes and fees are not modelled; figures exclude them and are not tax advice."
DISCLAIMER = "Deterministic local analysis for information only; not regulated financial or investment advice."


def _round_half_up(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _amount_metric(key: str, label: str, minor: int, currency: str) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "amount_minor": int(minor),
        "currency": currency,
        "formatted": format_minor(int(minor), currency),
    }


def _value_metric(key: str, label: str, value: Any, unit: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"key": key, "label": label, "value": value}
    if unit:
        payload["unit"] = unit
    return payload


def _text_metric(key: str, label: str, value: str) -> dict[str, Any]:
    return {"key": key, "label": label, "value": value}


def _recurring_expenses(snapshot: FinancialSnapshot) -> list[Any]:
    return [
        item
        for item in snapshot.recurring
        if item.status != "dismissed" and category_type(item.category) == "expense"
    ]


def _month_diff(as_of: date, target: date) -> int:
    months = (target.year - as_of.year) * 12 + (target.month - as_of.month)
    if target.day < as_of.day:
        months -= 1
    return max(0, months)


def _goal_local(snapshot: FinancialSnapshot, goal: Any) -> dict[str, Any]:
    target = parse_date(goal.target_date)
    months_remaining = _month_diff(snapshot.as_of, target)
    gap = max(0, goal.target_amount_minor - goal.current_saved_minor)
    if months_remaining > 0:
        required = _round_half_up(Decimal(gap) / Decimal(months_remaining))
    else:
        required = gap
    share = (goal.current_saved_minor / goal.target_amount_minor) if goal.target_amount_minor > 0 else 0.0
    return {
        "months_remaining": months_remaining,
        "required_monthly_minor": required,
        "goal_share": round(share, 4),
        "gap_minor": gap,
    }


def _category_breakdown(
    snapshot: FinancialSnapshot, category_totals: dict[str, int] | None
) -> list[tuple[str, int]]:
    if category_totals is not None:
        totals = {k: int(v) for k, v in category_totals.items() if int(v) != 0}
    else:
        totals = {c.category: int(c.amount_minor) for c in snapshot.spending_by_category}
    return sorted(
        [(k, v) for k, v in totals.items() if category_type(k) == "expense" and v > 0],
        key=lambda item: (-item[1], item[0]),
    )


def _current_allocation(snapshot: FinancialSnapshot) -> dict[str, int]:
    cash = max(0, snapshot.liquid_funds_minor)
    equity = bonds = other = 0
    for holding in snapshot.holdings:
        value = max(0, holding.value_base_minor)
        asset_class = (holding.asset_class or "").lower()
        if asset_class in {"equity", "equities", "stock", "stocks"}:
            equity += value
        elif asset_class in {"bond", "bonds", "fixed_income"}:
            bonds += value
        elif asset_class == "cash":
            cash += value
        else:
            other += value
    if snapshot.total_assets_minor > cash + equity + bonds + other:
        other += snapshot.total_assets_minor - (cash + equity + bonds + other)
    return {"CASH": cash, "BONDS": bonds, "EQUITY": equity, "OTHER": other}


def build_local_answer(
    snapshot: FinancialSnapshot,
    intent: str,
    params: dict[str, Any] | None = None,
    *,
    settings: Settings | None = None,
    evidence: list[dict[str, Any]] | None = None,
    category_totals: dict[str, int] | None = None,
    scenario_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    settings = settings or get_settings()
    params = dict(params or {})
    base = snapshot.base_currency
    bands, raw = compute_bands(snapshot)
    evidence = list(evidence or [])
    metrics: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    recommendations: list[str] = []
    assumptions: list[str] = [
        f"Figures are in {base} and derive from reconciled local ledger transactions; flows use transaction-date FX."
    ]
    limitations: list[str] = [DISCLAIMER]
    headline = ""
    summary = ""
    charts: list[dict[str, Any]] = [
        {
            "type": "cashflow_history",
            "title": "Monthly income, expenses and net savings (base currency)",
            "points": [
                {
                    "month": m.month,
                    "income_minor": m.income_minor,
                    "expenses_minor": m.expenses_minor,
                    "net_minor": m.net_minor,
                }
                for m in snapshot.monthly
            ],
        }
    ]

    if intent == "spending_summary":
        months = int(params.get("months", 3))
        window = snapshot.monthly[-months:] if months > 0 else []
        total = sum(m.expenses_minor for m in window)
        avg = _round_half_up(Decimal(total) / Decimal(len(window))) if window else 0
        breakdown = _category_breakdown(snapshot, category_totals)
        top_category = breakdown[0][0] if breakdown else "none"
        top_amount = breakdown[0][1] if breakdown else 0
        top_share = round(top_amount / total * 100, 1) if total > 0 else 0.0
        headline = (
            f"Spending over the last {len(window)} complete month(s) was {format_minor(total, base)}"
            + (f"; {label_for(top_category)} was the largest category." if top_category != "none" else ".")
        )
        summary = (
            f"Average monthly spending was {format_minor(avg, base)}. "
            f"The largest expense category was {label_for(top_category)} "
            f"({format_minor(top_amount, base)}, {top_share:.1f}% of spending)."
        )
        metrics = [
            _amount_metric("total_expenses_minor", f"Total expenses ({len(window)} months)", total, base),
            _amount_metric("monthly_average_minor", "Monthly average expenses", avg, base),
            _text_metric("top_category", "Largest category", top_category),
            _amount_metric("top_category_amount_minor", "Largest category amount", top_amount, base),
            _value_metric("window_months", "Window (complete months)", len(window), "months"),
        ]
        tables.append(
            {
                "title": "Spending by category",
                "columns": ["Category", "Amount", "Share"],
                "rows": [
                    [label_for(cat), format_minor(amount, base), f"{(amount / total * 100 if total else 0):.1f}%"]
                    for cat, amount in breakdown
                ],
            }
        )
        if bands.get("spending_pace_band") in {"above", "well_above"}:
            recommendations.append("Spending in the latest complete month is above its recent baseline; review discretionary categories.")
        else:
            recommendations.append("Spending pace is in line with the recent baseline; keep monitoring the largest category.")

    elif intent == "recurring_payments":
        months_window = int(params.get("months", 3))
        window_start, window_end = rolling_window_months(snapshot.as_of, max(1, months_window))
        all_items = _recurring_expenses(snapshot)
        items = []
        for item in all_items:
            if not item.last_seen_date:
                items.append(item)
                continue
            try:
                seen = parse_date(item.last_seen_date)
            except ValueError:
                items.append(item)
                continue
            if window_start <= seen <= window_end:
                items.append(item)
        monthly_total = sum(_recurring_monthly_base(item, base) for item in items)
        headline = (
            f"{len(items)} recurring payment(s) detected, about {format_minor(monthly_total, base)} per month."
            if items
            else "No recurring expense patterns were detected in the reconciled history."
        )
        summary = (
            "Recurring candidates are grouped by merchant, cadence and amount consistency; "
            "suspected subscriptions remain unconfirmed until reviewed."
        )
        metrics = [
            _amount_metric("monthly_recurring_total_minor", "Recurring expenses per month", monthly_total, base),
            _value_metric("recurring_count", "Recurring items", len(items), "items"),
        ]
        tables.append(
            {
                "title": "Recurring payments",
                "columns": ["Merchant", "Category", "Cadence", "Amount", "Confidence", "Status", "Next expected"],
                "rows": [
                    [
                        item.display_name,
                        label_for(item.category),
                        item.cadence,
                        format_minor(_recurring_monthly_base(item, base), base),
                        f"{item.confidence:.2f}",
                        item.status,
                        item.next_expected_date or "—",
                    ]
                    for item in sorted(items, key=lambda i: (-_recurring_monthly_base(i, base), i.display_name))
                ],
            }
        )
        suspected = [item for item in items if item.status == "suspected"]
        if suspected:
            recommendations.append(
                f"Review {len(suspected)} suspected recurring item(s) and confirm or dismiss them before acting on them."
            )
        if bands.get("recurring_share_band") in {"40_to_60_pct", "60_plus_pct"}:
            recommendations.append("Recurring commitments consume a large share of spending; reviewing subscriptions may free cash flow.")

    elif intent == "liquidity_forecast":
        horizon = int(params.get("horizon_months", 6))
        runway = raw.get("runway_months")
        liquid = snapshot.liquid_funds_minor
        income = snapshot.trailing_income_median_minor
        expenses = snapshot.trailing_expenses_median_minor
        end_cash = liquid + horizon * (income - expenses)
        runway_text = f"{runway:.2f}" if runway is not None else "unavailable"
        headline = (
            f"Liquid funds of {format_minor(liquid, base)} cover about {runway_text} months of median spending."
            if runway is not None
            else "A liquidity runway cannot be computed safely from the current history."
        )
        summary = (
            f"Over the next {horizon} month(s), using trailing three-month medians "
            f"({format_minor(income, base)} income, {format_minor(expenses, base)} expenses), "
            f"end-of-horizon cash is projected at {format_minor(end_cash, base)} before one-off events."
        )
        metrics = [
            _amount_metric("liquid_funds_minor", "Liquid funds", liquid, base),
            _value_metric("runway_months", "Liquidity runway", round(runway, 2) if runway is not None else None, "months"),
            _text_metric("runway_band", "Runway band", str(bands.get("liquidity_runway_band"))),
            _value_metric("horizon_months", "Horizon", horizon, "months"),
            _amount_metric("end_cash_base_minor", "Projected end-of-horizon cash", end_cash, base),
            _amount_metric("monthly_net_savings_minor", "Trailing median monthly net savings", income - expenses, base),
        ]
        assumptions.append(TAX_ASSUMPTION)
        if scenario_results:
            tables.append(
                {
                    "title": "Scenario comparison",
                    "columns": ["Scenario", "End cash", "Minimum cash", "First negative month"],
                    "rows": [
                        [
                            s.get("id", "?"),
                            format_minor(s.get("metrics", {}).get("end_cash_minor", 0), base),
                            format_minor(s.get("metrics", {}).get("min_cash_minor", 0), base),
                            str(s.get("metrics", {}).get("first_shortfall_month") or "none"),
                        ]
                        for s in scenario_results
                    ],
                }
            )
        if bands.get("liquidity_runway_band") in {"lt_1_month", "1_to_3_months"}:
            recommendations.append("The cash buffer is below three months of median spending; prioritise rebuilding the reserve.")
        else:
            recommendations.append("Keep the reserve at or above three months of essential spending and re-check after large planned outflows.")

    elif intent == "goal_feasibility":
        horizon = int(params.get("horizon_months", 6))
        goal = None
        goal_id = params.get("goal_id")
        if goal_id:
            goal = next((g for g in snapshot.goals if g.goal_id == goal_id), None)
        if goal is None and snapshot.goals:
            goal = sorted(snapshot.goals, key=lambda g: (g.target_date, g.goal_id))[0]
        if goal is None:
            headline = "No goal is configured; goal feasibility cannot be assessed."
            summary = "Create a goal with a target amount and date to assess feasibility locally."
            metrics = [_text_metric("goal_status", "Goal", "none_configured")]
            recommendations.append("Add a savings goal to enable goal-feasibility analysis.")
            assumptions.append(TAX_ASSUMPTION)
        else:
            goal_info = _goal_local(snapshot, goal)
            required = goal_info["required_monthly_minor"]
            share_pct = goal_info["goal_share"] * 100
            on_track = snapshot.trailing_net_median_minor >= required
            headline = (
                f"{goal.name}: {share_pct:.1f}% funded; about {format_minor(required, base)} per month is needed to reach the target."
            )
            summary = (
                f"Current saved amount is {format_minor(goal.current_saved_minor, goal.currency)} of "
                f"{format_minor(goal.target_amount_minor, goal.currency)} with {goal_info['months_remaining']} month(s) remaining. "
                f"Trailing median monthly net savings are {format_minor(snapshot.trailing_net_median_minor, base)}."
            )
            metrics = [
                _value_metric("goal_share", "Goal progress (share)", goal_info["goal_share"]),
                _amount_metric("required_monthly_minor", "Required monthly contribution", required, base),
                _value_metric("months_remaining", "Months remaining", goal_info["months_remaining"], "months"),
                _amount_metric("goal_current_minor", "Current saved (goal currency)", goal.current_saved_minor, goal.currency),
                _amount_metric("goal_target_minor", "Target (goal currency)", goal.target_amount_minor, goal.currency),
                _amount_metric("goal_gap_minor", "Remaining gap (goal currency)", goal_info["gap_minor"], goal.currency),
                _amount_metric("trailing_net_savings_minor", "Trailing monthly net savings", snapshot.trailing_net_median_minor, base),
            ]
            assumptions.append(TAX_ASSUMPTION)
            if on_track:
                recommendations.append("Trailing net savings cover the required monthly contribution; maintain the current plan.")
            else:
                shortfall = max(0, required - max(0, snapshot.trailing_net_median_minor))
                recommendations.append(
                    f"Increase monthly saving by at least {format_minor(shortfall, base)} or extend the target date."
                )
            if goal_info["months_remaining"] > 0:
                tables.append(
                    {
                        "title": "Goal plan",
                        "columns": ["Months remaining", "Required / month", "Current / month", "Gap / month"],
                        "rows": [
                            [
                                str(goal_info["months_remaining"]),
                                format_minor(required, base),
                                format_minor(snapshot.trailing_net_median_minor, base),
                                format_minor(max(0, required - snapshot.trailing_net_median_minor), base),
                            ]
                        ],
                    }
                )
            if scenario_results:
                tables.append(
                    {
                        "title": "Scenario impact on cash",
                        "columns": ["Scenario", "End cash", "First negative month"],
                        "rows": [
                            [
                                s.get("id", "?"),
                                format_minor(s.get("metrics", {}).get("end_cash_minor", 0), base),
                                str(s.get("metrics", {}).get("first_shortfall_month") or "none"),
                            ]
                            for s in scenario_results
                        ],
                    }
                )

    elif intent == "fx_exposure":
        total = snapshot.total_assets_minor
        non_base = int(raw.get("non_base_assets_minor") or 0)
        pct = round((non_base / total * 100) if total > 0 else 0.0, 2)
        headline = (
            f"{pct:.2f}% of assets ({format_minor(non_base, base)}) are held in non-{base} currencies."
            if total > 0
            else "No assets are available to compute FX exposure."
        )
        summary = (
            "FX exposure includes non-base cash accounts and holdings valued at as-of rates. "
            "Stale or missing rates are flagged and are never replaced with 1:1."
        )
        metrics = [
            _value_metric("fx_exposure_pct", "FX exposure", pct, "pct"),
            _amount_metric("non_base_assets_minor", "Non-base assets", non_base, base),
            _amount_metric("total_assets_minor", "Total assets", total, base),
            _text_metric("fx_exposure_band", "FX exposure band", str(bands.get("fx_exposure_band"))),
        ]
        tables.append(
            {
                "title": "Non-base positions",
                "columns": ["Account / holding", "Currency", "Value in base"],
                "rows": [
                    *[
                        [a.name, a.currency, format_minor(a.base_balance_minor, base)]
                        for a in snapshot.accounts
                        if a.kind == "asset" and a.currency != base
                    ],
                    *[
                        [f"{h.name} ({h.symbol})", h.currency or h.price_currency, format_minor(h.value_base_minor, base)]
                        for h in snapshot.holdings
                        if (h.currency or h.price_currency) != base
                    ],
                ],
            }
        )
        assumptions.append("Foreign assets are translated at as-of FX rates; no hedge or forward rates are assumed.")
        if bands.get("fx_exposure_band") in {"50_to_75_pct", "gte_75_pct", "25_to_50_pct"}:
            recommendations.append("Consider whether the non-base currency concentration matches your spending and goals.")
        else:
            recommendations.append("FX concentration is limited relative to total assets; monitor rate movements for foreign holdings.")

    elif intent == "portfolio_scenario":
        horizon = int(params.get("horizon_months", 6))
        total_holdings = snapshot.total_holdings_minor
        net_worth = snapshot.net_worth_minor
        conc = raw.get("concentration_pct")
        allocation = raw.get("allocation_bands") or {}
        current_values = _current_allocation(snapshot)
        total_assets = snapshot.total_assets_minor
        allocation_pct = {
            key: round((value / total_assets * 100) if total_assets > 0 else 0.0, 2)
            for key, value in current_values.items()
        }
        headline = (
            f"Net worth is {format_minor(net_worth, base)}; the largest holding is {conc:.2f}% of priced holdings."
            if conc is not None
            else f"Net worth is {format_minor(net_worth, base)}; no priced holdings are available for concentration analysis."
        )
        summary = (
            f"Holdings are valued locally at {format_minor(total_holdings, base)}. "
            "Any cloud rebalancing proposal is re-validated locally against reserve, concentration and allocation-sum constraints; "
            "no trades are executed."
        )
        metrics = [
            _amount_metric("net_worth_minor", "Net worth", net_worth, base),
            _amount_metric("total_holdings_minor", "Priced holdings", total_holdings, base),
            _value_metric("concentration_pct", "Largest holding share", round(conc, 2) if conc is not None else None, "pct"),
            _text_metric("concentration_band", "Concentration band", str(bands.get("concentration_band"))),
            _value_metric("allocation_pct", "Current allocation", allocation_pct),
            _value_metric("allocation_band_labels", "Allocation bands", allocation),
            _value_metric("horizon_months", "Horizon", horizon, "months"),
        ]
        tables.append(
            {
                "title": "Holdings valued locally",
                "columns": ["Instrument", "Asset class", "Quantity", "Price", "Value", "Price date", "Stale"],
                "rows": [
                    [
                        f"{h.name} ({h.symbol})",
                        h.asset_class,
                        f"{Decimal(h.quantity_scaled) / Decimal(1_000_000):.6f}".rstrip("0").rstrip("."),
                        format_minor(h.price_minor, h.price_currency),
                        format_minor(h.value_base_minor, base),
                        h.price_as_of,
                        "yes" if h.price_stale else "no",
                    ]
                    for h in snapshot.holdings
                ],
            }
        )
        if scenario_results:
            tables.append(
                {
                    "title": "Scenario comparison",
                    "columns": ["Scenario", "End cash", "Minimum cash", "Net worth impact"],
                    "rows": [
                        [
                            s.get("id", "?"),
                            format_minor(s.get("metrics", {}).get("end_cash_minor", 0), base),
                            format_minor(s.get("metrics", {}).get("min_cash_minor", 0), base),
                            format_minor(s.get("metrics", {}).get("net_worth_impact_minor", 0), base),
                        ]
                        for s in scenario_results
                    ],
                }
            )
        assumptions.append(TAX_ASSUMPTION)
        assumptions.append("Target allocation amounts are recalculated locally; transaction costs and taxes are not modelled.")
        if bands.get("concentration_band") in {"60_to_80_pct", "gte_80_pct"}:
            recommendations.append("Portfolio concentration is high; review diversification against your risk profile.")
        else:
            recommendations.append("Keep any rebalancing within reserve and concentration constraints; no trades are executed by this platform.")
        if conc is None:
            limitations.append("Holdings or prices are missing; market value is not inferred.")

    else:  # pragma: no cover - guarded by validate_advice_params
        raise ValueError(f"Unsupported intent: {intent}")

    if not evidence:
        limitations.append("Retrieval evidence was unavailable; the numeric answer is still locally computed.")

    return {
        "headline": headline,
        "summary": summary,
        "metrics": metrics,
        "tables": tables,
        "scenarios": scenario_results or [],
        "recommendations": recommendations,
        "assumptions": assumptions,
        "limitations": limitations,
        "evidence": evidence,
        "charts": charts,
        "computed_locally": True,
        "intent": intent,
        "as_of": snapshot.as_of.isoformat(),
        "base_currency": base,
        "snapshot_digest": snapshot.digest,
    }
