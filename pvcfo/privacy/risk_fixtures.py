"""Loading helpers for frozen synthetic risk fixtures (dev/held-out)."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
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


def _date(value: Any) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def snapshot_from_dict(payload: dict[str, Any]) -> FinancialSnapshot:
    return FinancialSnapshot(
        workspace_id=str(payload["workspace_id"]),
        as_of=_date(payload["as_of"]),
        base_currency=str(payload.get("base_currency", "EUR")),
        risk_profile=str(payload.get("risk_profile", "conservative")),
        accounts=[AccountBalance(**item) for item in payload.get("accounts", [])],
        total_assets_minor=int(payload.get("total_assets_minor", 0)),
        total_liabilities_minor=int(payload.get("total_liabilities_minor", 0)),
        total_holdings_minor=int(payload.get("total_holdings_minor", 0)),
        liquid_funds_minor=int(payload.get("liquid_funds_minor", 0)),
        net_worth_minor=int(payload.get("net_worth_minor", 0)),
        monthly=[MonthlyFlow(**item) for item in payload.get("monthly", [])],
        trailing_months=int(payload.get("trailing_months", 3)),
        trailing_income_median_minor=int(payload.get("trailing_income_median_minor", 0)),
        trailing_expenses_median_minor=int(payload.get("trailing_expenses_median_minor", 0)),
        trailing_net_median_minor=int(payload.get("trailing_net_median_minor", 0)),
        spending_by_category=[
            CategorySpend(**item) for item in payload.get("spending_by_category", [])
        ],
        holdings=[HoldingValuation(**item) for item in payload.get("holdings", [])],
        goals=[GoalView(**item) for item in payload.get("goals", [])],
        recurring=[RecurringView(**item) for item in payload.get("recurring", [])],
        historical_months_available=int(payload.get("historical_months_available", 0)),
        market=dict(payload.get("market") or {}),
        warnings=list(payload.get("warnings") or []),
        ledger_transaction_count=int(payload.get("ledger_transaction_count", 0)),
    )


def load_risk_split(path: str | Path) -> dict[str, Any]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("profiles"), list):
        raise ValueError("Risk fixture split is malformed")
    return raw
