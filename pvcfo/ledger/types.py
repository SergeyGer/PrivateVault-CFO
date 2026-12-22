"""Frozen data contract for financial snapshots.

The ledger builds one :class:`FinancialSnapshot` per workspace and business
date.  The privacy compiler, advisor, overview API, scenario engine and audit
trail all consume the same snapshot object, and the snapshot digest is the
value bound into consent tokens.  Changes to this contract require updating the
snapshot digest and the ADR.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from pvcfo.core.canonical import canonical_json, sha256_hex


@dataclass(frozen=True)
class AccountBalance:
    account_id: str
    name: str
    kind: str  # asset | liability
    subtype: str
    currency: str
    institution: str | None
    asset_class: str | None
    is_liability: bool
    identifier_masked: str | None
    # Ledger-signed balance in the account's own currency.
    balance_minor: int
    # Ledger-signed balance converted to the workspace base currency at as-of rate.
    base_balance_minor: int
    fx_rate: str | None = None
    fx_date: str | None = None
    fx_stale: bool = False
    # Positive amount owed for liabilities; equals -base_balance_minor for liabilities.
    amount_owed_base_minor: int = 0


@dataclass(frozen=True)
class MonthlyFlow:
    month: str  # YYYY-MM
    income_minor: int  # base currency
    expenses_minor: int  # base currency (positive)
    net_minor: int  # income - expenses


@dataclass(frozen=True)
class CategorySpend:
    category: str
    amount_minor: int
    share_pct: float


@dataclass(frozen=True)
class HoldingValuation:
    holding_id: str
    account_id: str
    instrument_id: str
    symbol: str
    name: str
    asset_class: str
    quantity_scaled: int
    price_minor: int
    price_currency: str
    price_as_of: str
    price_source: str
    price_stale: bool
    value_minor: int  # in price currency
    value_base_minor: int
    fx_rate: str | None = None
    fx_stale: bool = False
    currency: str | None = None


@dataclass(frozen=True)
class GoalView:
    goal_id: str
    name: str
    target_amount_minor: int
    currency: str
    target_date: str
    current_saved_minor: int
    monthly_contribution_minor: int
    target_base_minor: int
    current_saved_base_minor: int
    share: float
    months_remaining: int
    required_monthly_minor: int  # base currency, additional saving needed per month


@dataclass(frozen=True)
class RecurringView:
    item_id: str | None
    merchant_key: str
    display_name: str
    category: str
    cadence: str
    average_amount_minor: int
    currency: str
    occurrence_count: int
    confidence: float
    status: str  # suspected | confirmed | dismissed
    last_seen_date: str | None
    next_expected_date: str | None
    average_amount_base_minor: int = 0
    monthly_equivalent_base_minor: int = 0


@dataclass
class FinancialSnapshot:
    workspace_id: str
    as_of: date
    base_currency: str
    risk_profile: str
    accounts: list[AccountBalance] = field(default_factory=list)
    total_assets_minor: int = 0
    total_liabilities_minor: int = 0  # positive amount owed
    total_holdings_minor: int = 0  # in base currency
    liquid_funds_minor: int = 0
    net_worth_minor: int = 0
    monthly: list[MonthlyFlow] = field(default_factory=list)  # last 12 complete months
    trailing_months: int = 3
    trailing_income_median_minor: int = 0
    trailing_expenses_median_minor: int = 0
    trailing_net_median_minor: int = 0
    spending_by_category: list[CategorySpend] = field(default_factory=list)  # trailing 3 complete months
    holdings: list[HoldingValuation] = field(default_factory=list)
    goals: list[GoalView] = field(default_factory=list)
    recurring: list[RecurringView] = field(default_factory=list)
    historical_months_available: int = 0
    market: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    ledger_transaction_count: int = 0

    def _digest_payload(self) -> dict[str, Any]:
        payload = asdict(self)
        payload.pop("warnings", None)
        payload["as_of"] = self.as_of.isoformat()
        return payload

    def to_dict(self, *, include_warnings: bool = True) -> dict[str, Any]:
        payload = asdict(self)
        payload["as_of"] = self.as_of.isoformat()
        if not include_warnings:
            payload.pop("warnings", None)
        return payload

    @property
    def digest(self) -> str:
        return sha256_hex(canonical_json(self._digest_payload()))

    def digest_payload_json(self) -> str:
        """Canonical JSON of exactly the data covered by :attr:`digest`."""
        return canonical_json(self._digest_payload())
