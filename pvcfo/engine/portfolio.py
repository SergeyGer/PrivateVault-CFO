"""Portfolio valuation, allocation, FX exposure, concentration and rebalancing."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.core.money import format_decimal
from pvcfo.db.models import Instrument, Workspace
from pvcfo.ledger.snapshot import (
    build_financial_snapshot,
    resolve_as_of,
    resolve_settings,
    resolve_workspace,
)
from pvcfo.ledger.types import FinancialSnapshot, HoldingValuation

ALLOCATION_ORDER: tuple[str, ...] = ("cash", "equity", "bonds", "other")
_HOLDING_CLASS_MAP = {
    "equity": "equity",
    "bonds": "bonds",
    "bond": "bonds",
    "cash": "cash",
    "real_estate": "other",
    "crypto": "other",
    "fund": "other",
}


def _round_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 6)


def _pct(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator * 100.0, 2)


def value_position(quantity_scaled: int, price_minor: int) -> int:
    """Market value in the price currency (quantity is scaled by 1e6)."""
    with localcontext() as ctx:
        ctx.prec = 38
        value = Decimal(int(quantity_scaled)) * Decimal(int(price_minor)) / Decimal(1_000_000)
        return _round_int(value)


# ``position_valuation`` reads naturally for callers of the contract wording.
position_valuation = value_position


def _holding_class(asset_class: str | None) -> str:
    return _HOLDING_CLASS_MAP.get((asset_class or "").lower(), "other")


def allocation_breakdown(snapshot: FinancialSnapshot) -> list[dict[str, Any]]:
    """Allocation of total assets into cash/equity/bonds/other buckets.

    ``cash`` is the ledger value of checking/savings/cash accounts; ``equity``
    and ``bonds`` come from holdings' asset classes; ``other`` captures
    everything else (non-liquid asset accounts, real-estate/crypto/fund and
    unknown holdings).  Buckets always sum to ``total_assets_minor``.
    """
    total_assets = snapshot.total_assets_minor
    if total_assets <= 0:
        return []
    equity = 0
    bonds = 0
    for holding in snapshot.holdings:
        bucket = _holding_class(holding.asset_class)
        if bucket == "equity":
            equity += holding.value_base_minor
        elif bucket == "bonds":
            bonds += holding.value_base_minor
    cash = snapshot.liquid_funds_minor
    other = total_assets - cash - equity - bonds
    values = {"cash": cash, "equity": equity, "bonds": bonds, "other": other}
    result: list[dict[str, Any]] = []
    for bucket in ALLOCATION_ORDER:
        value = values[bucket]
        if value == 0:
            continue
        result.append(
            {
                "asset_class": bucket,
                "value_minor": value,
                "share_pct": _pct(value, total_assets),
                "share": _ratio(value, total_assets),
            }
        )
    return result


# Backwards/alternative naming used by reports and the compiler.
compute_allocation = allocation_breakdown


def allocation_by_asset_class(snapshot: FinancialSnapshot) -> list[dict[str, Any]]:
    """Raw holdings allocation grouped by instrument asset class."""
    total = snapshot.total_holdings_minor
    values: dict[str, int] = {}
    for holding in snapshot.holdings:
        values[holding.asset_class] = values.get(holding.asset_class, 0) + holding.value_base_minor
    rows = [
        {
            "asset_class": asset_class,
            "value_minor": value,
            "share_pct": _pct(value, total),
            "share": _ratio(value, total),
        }
        for asset_class, value in values.items()
        if value != 0
    ]
    rows.sort(key=lambda row: (-row["value_minor"], row["asset_class"]))
    return rows


def fx_exposure(snapshot: FinancialSnapshot) -> dict[str, Any]:
    """Non-base-currency assets as a share of total assets, with currency mix."""
    total_assets = snapshot.total_assets_minor
    by_currency: dict[str, int] = {}
    non_base = 0
    for account in snapshot.accounts:
        if account.kind != "asset" or account.currency == snapshot.base_currency:
            continue
        if account.base_balance_minor:
            non_base += account.base_balance_minor
            by_currency[account.currency] = (
                by_currency.get(account.currency, 0) + account.base_balance_minor
            )
    for holding in snapshot.holdings:
        if holding.price_currency == snapshot.base_currency:
            continue
        if holding.value_base_minor:
            non_base += holding.value_base_minor
            by_currency[holding.price_currency] = (
                by_currency.get(holding.price_currency, 0) + holding.value_base_minor
            )
    return {
        "non_base_assets_minor": non_base,
        "total_assets_minor": total_assets,
        "share": _ratio(non_base, total_assets),
        "fx_exposure_pct": _pct(non_base, total_assets),
        "by_currency": [
            {"currency": currency, "value_base_minor": value}
            for currency, value in sorted(by_currency.items())
        ],
    }


compute_fx_exposure = fx_exposure


def concentration(snapshot: FinancialSnapshot) -> dict[str, Any]:
    """Largest single holding as a share of total holdings market value."""
    total_holdings = snapshot.total_holdings_minor
    if not snapshot.holdings or total_holdings <= 0:
        return {
            "largest_holding_minor": 0,
            "largest_symbol": None,
            "total_holdings_minor": total_holdings,
            "share": 0.0,
            "concentration_pct": 0.0,
            "holding_count": 0,
        }
    largest = max(snapshot.holdings, key=lambda h: (h.value_base_minor, h.symbol, h.holding_id))
    return {
        "largest_holding_minor": largest.value_base_minor,
        "largest_symbol": largest.symbol,
        "largest_holding_id": largest.holding_id,
        "total_holdings_minor": total_holdings,
        "share": _ratio(largest.value_base_minor, total_holdings),
        "concentration_pct": _pct(largest.value_base_minor, total_holdings),
        "holding_count": len(snapshot.holdings),
    }


compute_concentration = concentration


def _normalised_weights(targets: Mapping[str, float | int | Decimal]) -> dict[str, Decimal]:
    if not targets:
        raise ValueError("At least one target weight is required")
    weights: dict[str, Decimal] = {}
    for asset_class, weight in targets.items():
        value = Decimal(str(weight))
        if value < 0:
            raise ValueError("Target weights must be non-negative")
        weights[str(asset_class)] = value
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("Target weights must sum to a positive value")
    return {key: value / total for key, value in weights.items()}


def target_allocation_amounts(
    total_value_minor: int, targets: Mapping[str, float | int | Decimal]
) -> dict[str, int]:
    """Split ``total_value_minor`` by target weights.

    Weights may be fractions or percentages; they are normalised to sum to one.
    Amounts are rounded half-up and the rounding remainder is assigned to the
    largest-weight bucket so the result sums exactly to ``total_value_minor``.
    """
    if not isinstance(total_value_minor, int) or isinstance(total_value_minor, bool):
        raise ValueError("total_value_minor must be an integer")
    if total_value_minor < 0:
        raise ValueError("total_value_minor must be non-negative")
    normalized = _normalised_weights(targets)
    total_value = Decimal(total_value_minor)
    with localcontext() as ctx:
        ctx.prec = 38
        amounts = {
            key: _round_int(total_value * weight) for key, weight in normalized.items()
        }
    remainder = total_value_minor - sum(amounts.values())
    if remainder:
        largest_key = sorted(normalized.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        amounts[largest_key] += remainder
    return dict(sorted(amounts.items()))


def _quantity_text(quantity_scaled: int) -> str:
    with localcontext() as ctx:
        ctx.prec = 38
        value = Decimal(int(quantity_scaled)) / Decimal(1_000_000)
    return format_decimal(value, 6).rstrip("0").rstrip(".") or "0"


def _holding_item(holding: HoldingValuation, account_name: str | None) -> dict[str, Any]:
    return {
        "holding_id": holding.holding_id,
        "account_id": holding.account_id,
        "account_name": account_name,
        "instrument_id": holding.instrument_id,
        "symbol": holding.symbol,
        "name": holding.name,
        "asset_class": holding.asset_class,
        "quantity_scaled": holding.quantity_scaled,
        "quantity": _quantity_text(holding.quantity_scaled),
        "price_minor": holding.price_minor,
        "price_currency": holding.price_currency,
        "price_as_of": holding.price_as_of,
        "price_source": holding.price_source,
        "price_stale": holding.price_stale,
        "value_minor": holding.value_minor,
        "value_base_minor": holding.value_base_minor,
        "fx_rate": holding.fx_rate,
        "fx_stale": holding.fx_stale,
    }


def build_portfolio_view(
    session: Session,
    workspace: Workspace | str,
    *,
    as_of: date | datetime | str | None = None,
    settings: Any | None = None,
    targets: Mapping[str, float | int | Decimal] | None = None,
) -> dict[str, Any]:
    """API-shaped portfolio view: holdings, instruments, prices, allocation, FX."""
    resolved_settings = resolve_settings(settings)
    as_of_date = resolve_as_of(as_of, resolved_settings)
    workspace_obj = resolve_workspace(session, workspace)
    snapshot = build_financial_snapshot(
        session, workspace_obj, as_of=as_of_date, settings=resolved_settings
    )
    account_names = {account.account_id: account.name for account in snapshot.accounts}
    holdings = [_holding_item(h, account_names.get(h.account_id)) for h in snapshot.holdings]

    instrument_ids = sorted({h.instrument_id for h in snapshot.holdings})
    instruments: list[dict[str, Any]] = []
    if instrument_ids:
        rows = session.scalars(
            select(Instrument)
            .where(
                Instrument.workspace_id == workspace_obj.id,
                Instrument.id.in_(instrument_ids),
            )
            .order_by(Instrument.symbol.asc(), Instrument.id.asc())
        ).all()
        instruments = [
            {
                "id": instrument.id,
                "symbol": instrument.symbol,
                "name": instrument.name,
                "asset_class": instrument.asset_class,
                "currency": instrument.currency,
            }
            for instrument in rows
        ]

    prices: dict[str, dict[str, Any]] = {}
    for holding in snapshot.holdings:
        prices.setdefault(
            holding.instrument_id,
            {
                "instrument_id": holding.instrument_id,
                "as_of_date": holding.price_as_of,
                "price_minor": holding.price_minor,
                "quote_currency": holding.price_currency,
                "source": holding.price_source,
                "is_stale": holding.price_stale,
            },
        )
    price_rows = sorted(prices.values(), key=lambda p: p["instrument_id"])

    allocation = allocation_breakdown(snapshot)
    view: dict[str, Any] = {
        "as_of": snapshot.as_of.isoformat(),
        "base_currency": snapshot.base_currency,
        "total_assets_minor": snapshot.total_assets_minor,
        "total_liabilities_minor": snapshot.total_liabilities_minor,
        "net_worth_minor": snapshot.net_worth_minor,
        "liquid_funds_minor": snapshot.liquid_funds_minor,
        "total_holdings_minor": snapshot.total_holdings_minor,
        "holding_count": len(snapshot.holdings),
        "holdings": holdings,
        "instruments": instruments,
        "prices": price_rows,
        "allocation": allocation,
        "allocation_by_asset_class": allocation_by_asset_class(snapshot),
        "fx_exposure": fx_exposure(snapshot),
        "concentration": concentration(snapshot),
        "target_allocation": None,
        "warnings": list(snapshot.warnings),
    }
    if targets is not None:
        normalized = _normalised_weights(targets)
        view["target_allocation"] = {
            "weights": {key: float(value) for key, value in sorted(normalized.items())},
            "amounts_minor": target_allocation_amounts(
                snapshot.total_assets_minor, targets
            ),
        }
    return view


# Short aliases for callers that use the description names directly.
allocation = allocation_breakdown
portfolio_allocation = allocation_breakdown
fx_exposure_summary = fx_exposure
