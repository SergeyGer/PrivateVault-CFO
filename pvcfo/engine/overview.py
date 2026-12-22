"""API-shaped dashboard overview built once from the canonical snapshot."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pvcfo.core.money import format_minor
from pvcfo.db.models import ImportJob, Workspace
from pvcfo.engine.portfolio import allocation_breakdown
from pvcfo.ledger.reports import (
    _account_item,
    _snapshot_stale,
    list_accounts_view,  # re-exported for contract readers
)
from pvcfo.ledger.snapshot import (
    build_financial_snapshot,
    resolve_as_of,
    resolve_settings,
    resolve_workspace,
)


def _money_payload(amount_minor: int, currency: str) -> dict[str, Any]:
    return {"amount_minor": int(amount_minor), "formatted": format_minor(amount_minor, currency)}


def _savings_rate_pct(income_minor: int, expenses_minor: int) -> float:
    if income_minor <= 0:
        return 0.0
    return round((income_minor - expenses_minor) / income_minor * 100.0, 2)


def _runway(liquid_funds_minor: int, expenses_minor: int, historical_months: int) -> tuple[float | None, str]:
    if liquid_funds_minor <= 0:
        return 0.0, "non_positive"
    if historical_months <= 0 or expenses_minor <= 0:
        return None, "unknown"
    runway = round(liquid_funds_minor / expenses_minor, 2)
    if runway < 1:
        band = "lt_1_month"
    elif runway < 3:
        band = "1_to_3_months"
    elif runway < 6:
        band = "3_to_6_months"
    elif runway < 12:
        band = "6_to_12_months"
    else:
        band = "gt_12_months"
    return runway, band


def _synthetic_flag(workspace: Workspace, settings: Any) -> bool:
    """Best-effort synthetic-data flag (Workspace has no dedicated column)."""
    explicit = getattr(workspace, "synthetic_data", None)
    if explicit is not None:
        return bool(explicit)
    # The Workspace SQL model has no synthetic_data column; the local API
    # (session/demo routes) reports the reference platform as synthetic-only.
    # Mirror that until the model/workspace flag is extended.
    return True


def _last_import_at(session: Session, workspace_id: str) -> str | None:
    value = session.scalar(
        select(func.max(ImportJob.updated_at)).where(ImportJob.workspace_id == workspace_id)
    )
    return value.isoformat() if value is not None else None


def build_overview(
    session: Session,
    workspace: Workspace | str,
    *,
    as_of: date | datetime | str | None = None,
    settings: Any | None = None,
) -> dict[str, Any]:
    """Return the `/v1/overview` shape using the canonical snapshot."""
    resolved_settings = resolve_settings(settings)
    as_of_date = resolve_as_of(as_of, resolved_settings)
    workspace_obj = resolve_workspace(session, workspace)
    snapshot = build_financial_snapshot(
        session, workspace_obj, as_of=as_of_date, settings=resolved_settings
    )
    base = snapshot.base_currency
    stale = _snapshot_stale(snapshot)

    accounts = [_account_item(account) for account in snapshot.accounts]
    recurring = [
        {
            "item_id": item.item_id,
            "merchant_key": item.merchant_key,
            "display_name": item.display_name,
            "category": item.category,
            "cadence": item.cadence,
            "average_amount_minor": item.average_amount_minor,
            "currency": item.currency,
            "occurrence_count": item.occurrence_count,
            "confidence": item.confidence,
            "status": item.status,
            "last_seen_date": item.last_seen_date,
            "next_expected_date": item.next_expected_date,
        }
        for item in snapshot.recurring
        if item.status != "dismissed"
    ]
    goals = [
        {
            "goal_id": goal.goal_id,
            "name": goal.name,
            "target_amount_minor": goal.target_amount_minor,
            "currency": goal.currency,
            "target_date": goal.target_date,
            "current_saved_minor": goal.current_saved_minor,
            "monthly_contribution_minor": goal.monthly_contribution_minor,
            "share": goal.share,
            "required_monthly_minor": goal.required_monthly_minor,
        }
        for goal in snapshot.goals
    ]
    runway_months, runway_band = _runway(
        snapshot.liquid_funds_minor,
        snapshot.trailing_expenses_median_minor,
        snapshot.historical_months_available,
    )
    recurring_last_seen_values = [
        item.last_seen_date for item in snapshot.recurring if item.last_seen_date
    ]
    return {
        "as_of": snapshot.as_of.isoformat(),
        "base_currency": base,
        "risk_profile": snapshot.risk_profile,
        "synthetic_data": _synthetic_flag(workspace_obj, resolved_settings),
        "net_worth": {
            **_money_payload(snapshot.net_worth_minor, base),
            "stale": stale,
        },
        "assets": _money_payload(snapshot.total_assets_minor, base),
        "liabilities": _money_payload(snapshot.total_liabilities_minor, base),
        "liquid_funds": _money_payload(snapshot.liquid_funds_minor, base),
        "monthly_income": _money_payload(snapshot.trailing_income_median_minor, base),
        "monthly_expenses": _money_payload(snapshot.trailing_expenses_median_minor, base),
        "monthly_net_savings": _money_payload(snapshot.trailing_net_median_minor, base),
        "savings_rate_pct": _savings_rate_pct(
            snapshot.trailing_income_median_minor, snapshot.trailing_expenses_median_minor
        ),
        "liquidity_runway_months": runway_months,
        "liquidity_runway_band": runway_band,
        "cashflow": [
            {
                "month": flow.month,
                "income_minor": flow.income_minor,
                "expenses_minor": flow.expenses_minor,
                "net_minor": flow.net_minor,
            }
            for flow in snapshot.monthly
        ],
        "asset_allocation": allocation_breakdown(snapshot),
        "accounts": accounts,
        "recurring": recurring,
        "goals": goals,
        "data_freshness": {
            "fx_latest_date": snapshot.market.get("fx_latest_date"),
            "fx_stale": bool(snapshot.market.get("fx_stale", True)),
            "market_snapshot_date": snapshot.market.get("snapshot_date"),
            "market_stale": bool(snapshot.market.get("market_stale", True)),
            "last_import_at": _last_import_at(session, workspace_obj.id),
            "recurring_last_seen": (
                max(recurring_last_seen_values) if recurring_last_seen_values else None
            ),
        },
        "warnings": list(snapshot.warnings),
    }


__all__ = ["build_overview", "list_accounts_view"]
