"""Build the canonical, frozen-contract :class:`FinancialSnapshot`.

All monetary aggregates are integer minor units converted to the workspace base
currency with explicit FX quotes.  Missing rates never fall back to 1:1; they
produce explicit warnings and leave the affected base value at zero.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, localcontext
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.core.errors import FXRateError, NotFoundError
from pvcfo.core.money import apply_rate_minor, normalise_currency
from pvcfo.core.timeutil import (
    add_months,
    month_end,
    month_label,
    month_start,
    parse_date,
    previous_month,
)
from pvcfo.db.models import (
    Account,
    Goal,
    Holding,
    Instrument,
    MarketSnapshot,
    Posting,
    Price,
    RecurringItem,
    Transaction,
    Workspace,
)
from pvcfo.engine.recurring import (
    detect_recurring_candidates,
    monthly_equivalent_minor,
    refresh_recurring_items,
)
from pvcfo.ledger.fx import (
    FxQuote,
    format_rate,
    get_fx_quote,
    is_stale_date,
    latest_rate_date,
)
from pvcfo.ledger.types import (
    AccountBalance,
    CategorySpend,
    FinancialSnapshot,
    GoalView,
    HoldingValuation,
    MonthlyFlow,
    RecurringView,
)

LIQUID_SUBTYPES = frozenset({"checking", "savings", "cash"})
TRAILING_MONTHS = 3


# ---------------------------------------------------------------------------
# Shared helpers (reports/overview/portfolio import these)
# ---------------------------------------------------------------------------


def resolve_settings(settings: Settings | None) -> Settings:
    return settings or get_settings()


def resolve_as_of(as_of: date | datetime | str | None, settings: Settings) -> date:
    if as_of is None:
        return settings.as_of
    if isinstance(as_of, datetime):
        return as_of.date()
    if isinstance(as_of, date):
        return as_of
    return parse_date(as_of)


def resolve_workspace(session: Session, workspace: Workspace | str) -> Workspace:
    if isinstance(workspace, Workspace):
        return workspace
    obj = session.get(Workspace, str(workspace))
    if obj is None:
        raise NotFoundError(f"Workspace {workspace!r} not found")
    return obj


def _round_int(value: Decimal) -> int:
    return int(value.to_integral_value(rounding=ROUND_HALF_UP))


def _median_int(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return int(ordered[middle])
    return _round_int((Decimal(ordered[middle - 1]) + Decimal(ordered[middle])) / Decimal(2))


def _pct(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator * 100.0, 2)


def _ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator, 6)


def _position_value(quantity_scaled: int, price_minor: int) -> int:
    with localcontext() as ctx:
        ctx.prec = 38
        value = Decimal(int(quantity_scaled)) * Decimal(int(price_minor)) / Decimal(1_000_000)
        return _round_int(value)


class _FxResolver:
    """Per-build cache of FX quotes / conversions with explicit missing warnings."""

    def __init__(self, session: Session, base_currency: str, settings: Settings) -> None:
        self.session = session
        self.base_currency = base_currency
        self.settings = settings
        self._cache: dict[tuple[str, date], FxQuote | None] = {}
        self.warnings: set[str] = set()

    def quote(self, currency: str, on_date: date) -> FxQuote | None:
        code = normalise_currency(currency)
        if code == self.base_currency:
            return FxQuote(
                rate=Decimal(1),
                rate_micros=100_000_000,
                as_of_date=on_date,
                source="identity",
                stale=False,
                direct=True,
            )
        key = (code, on_date)
        if key in self._cache:
            return self._cache[key]
        try:
            quote: FxQuote | None = get_fx_quote(
                self.session, code, self.base_currency, on_date, settings=self.settings
            )
        except FXRateError:
            quote = None
            self.warnings.add(
                f"fx_missing:{code}->{self.base_currency}:{on_date.isoformat()}"
            )
        self._cache[key] = quote
        return quote

    def convert(self, amount_minor: int, currency: str, on_date: date) -> tuple[int, FxQuote | None]:
        code = normalise_currency(currency)
        if code == self.base_currency:
            return int(amount_minor), self.quote(code, on_date)
        quote = self.quote(code, on_date)
        if quote is None:
            return 0, None
        return (
            apply_rate_minor(amount_minor, code, self.base_currency, quote.rate),
            quote,
        )


# ---------------------------------------------------------------------------
# Component builders
# ---------------------------------------------------------------------------


def _account_rows(session: Session, workspace_id: str) -> list[Account]:
    return list(
        session.scalars(
            select(Account)
            .where(
                Account.workspace_id == workspace_id,
                Account.is_system.is_(False),
                Account.kind.in_(("asset", "liability")),
            )
            .order_by(Account.kind.asc(), Account.name.asc(), Account.id.asc())
        ).all()
    )


def _balances_by_account(
    session: Session, workspace_id: str, account_ids: list[str], as_of: date
) -> dict[str, int]:
    if not account_ids:
        return {}
    rows = session.execute(
        select(Posting.account_id, func.coalesce(func.sum(Posting.amount_minor), 0))
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .where(
            Posting.workspace_id == workspace_id,
            Posting.account_id.in_(account_ids),
            Transaction.workspace_id == workspace_id,
            Transaction.status == "committed",
            Transaction.booking_date <= as_of,
        )
        .group_by(Posting.account_id)
    ).all()
    return {account_id: int(total or 0) for account_id, total in rows}


def _build_accounts(
    session: Session,
    workspace: Workspace,
    as_of: date,
    fx: _FxResolver,
) -> list[AccountBalance]:
    accounts = _account_rows(session, workspace.id)
    balances = _balances_by_account(session, workspace.id, [a.id for a in accounts], as_of)
    result: list[AccountBalance] = []
    for account in accounts:
        balance = balances.get(account.id, 0)
        base_balance, quote = fx.convert(balance, account.currency, as_of)
        if quote is None:
            fx_rate = None
            fx_date = None
            fx_stale = True
        else:
            fx_rate = format_rate(quote.rate)
            fx_date = quote.as_of_date.isoformat()
            fx_stale = quote.stale
        result.append(
            AccountBalance(
                account_id=account.id,
                name=account.name,
                kind=account.kind,
                subtype=account.subtype,
                currency=account.currency,
                institution=account.institution,
                asset_class=account.asset_class,
                is_liability=account.kind == "liability",
                identifier_masked=account.identifier_masked,
                balance_minor=balance,
                base_balance_minor=base_balance,
                fx_rate=fx_rate,
                fx_date=fx_date,
                fx_stale=fx_stale,
                amount_owed_base_minor=-base_balance if account.kind == "liability" else 0,
            )
        )
    return result


def _latest_prices(
    session: Session, workspace_id: str, instrument_ids: list[str], as_of: date
) -> dict[str, Price]:
    if not instrument_ids:
        return {}
    rows = session.scalars(
        select(Price)
        .where(
            Price.workspace_id == workspace_id,
            Price.instrument_id.in_(instrument_ids),
            Price.as_of_date <= as_of,
        )
        .order_by(
            Price.instrument_id.asc(),
            Price.as_of_date.asc(),
            Price.created_at.asc(),
            Price.source.asc(),
        )
    ).all()
    latest: dict[str, Price] = {}
    for price in rows:
        # Ordered ascending; the final row per instrument is the latest.
        latest[price.instrument_id] = price
    return latest


def _build_holdings(
    session: Session, workspace: Workspace, as_of: date, fx: _FxResolver
) -> list[HoldingValuation]:
    rows = session.execute(
        select(Holding, Instrument)
        .join(Instrument, Holding.instrument_id == Instrument.id)
        .where(
            Holding.workspace_id == workspace.id,
            Instrument.workspace_id == workspace.id,
            Holding.as_of_date <= as_of,
        )
        .order_by(
            Holding.account_id.asc(),
            Holding.instrument_id.asc(),
            Holding.as_of_date.asc(),
            Holding.created_at.asc(),
            Holding.id.asc(),
        )
    ).all()

    # Holdings are point-in-time snapshots: keep the latest row per position.
    latest: dict[tuple[str, str], tuple[Holding, Instrument]] = {}
    for holding, instrument in rows:
        latest[(holding.account_id, holding.instrument_id)] = (holding, instrument)
    if not latest:
        return []

    prices = _latest_prices(
        session, workspace.id, sorted({instrument.id for _, instrument in latest.values()}), as_of
    )
    valuations: list[HoldingValuation] = []
    for holding, instrument in latest.values():
        price = prices.get(instrument.id)
        if price is None:
            fx.warnings.add(f"holding_price_missing:{instrument.symbol}")
            continue
        value_minor = _position_value(holding.quantity_scaled, price.price_minor)
        value_base, quote = fx.convert(value_minor, price.quote_currency, as_of)
        if quote is None:
            fx_rate = None
            fx_stale = True
        else:
            fx_rate = format_rate(quote.rate)
            fx_stale = quote.stale
        price_stale = bool(price.is_stale) or is_stale_date(
            price.as_of_date, as_of, fx.settings.market_stale_hours
        )
        valuations.append(
            HoldingValuation(
                holding_id=holding.id,
                account_id=holding.account_id,
                instrument_id=instrument.id,
                symbol=instrument.symbol,
                name=instrument.name,
                asset_class=instrument.asset_class,
                quantity_scaled=holding.quantity_scaled,
                price_minor=price.price_minor,
                price_currency=price.quote_currency,
                price_as_of=price.as_of_date.isoformat(),
                price_source=price.source,
                price_stale=price_stale,
                value_minor=value_minor,
                value_base_minor=value_base,
                fx_rate=fx_rate,
                fx_stale=fx_stale,
                currency=instrument.currency,
            )
        )
    valuations.sort(key=lambda h: (h.account_id, h.symbol, h.instrument_id, h.holding_id))
    return valuations


def _build_monthly(
    session: Session,
    workspace: Workspace,
    as_of: date,
    fx: _FxResolver,
) -> tuple[list[MonthlyFlow], list[CategorySpend], int]:
    """Return (last-12 complete MonthlyFlow, trailing spending, history months)."""
    last_complete_month = previous_month(as_of)
    last_complete_end = month_end(last_complete_month)
    month_dates = [add_months(month_start(last_complete_month), -i) for i in range(11, -1, -1)]
    month_labels = [month_label(d) for d in month_dates]
    monthly_map: dict[str, dict[str, int]] = {
        label: {"income": 0, "expenses": 0} for label in month_labels
    }

    trailing_start = add_months(month_start(last_complete_month), -2)
    spending: dict[str, int] = {}

    rows = session.execute(
        select(
            Posting.amount_minor,
            Posting.currency,
            Transaction.booking_date,
            Account.kind,
            Account.category_key,
        )
        .join(Transaction, Posting.transaction_id == Transaction.id)
        .join(Account, Posting.account_id == Account.id)
        .where(
            Posting.workspace_id == workspace.id,
            Transaction.workspace_id == workspace.id,
            Transaction.status == "committed",
            Account.workspace_id == workspace.id,
            Account.is_system.is_(True),
            Account.kind.in_(("income", "expense")),
            Transaction.booking_date <= last_complete_end,
        )
    ).all()

    for amount_minor, currency, booking_date, kind, category_key in rows:
        base_amount, _ = fx.convert(int(amount_minor), currency, booking_date)
        month_key = month_label(booking_date)
        bucket = monthly_map.get(month_key)
        if bucket is not None:
            if kind == "income":
                bucket["income"] += -base_amount
            else:
                bucket["expenses"] += base_amount
        if (
            kind == "expense"
            and trailing_start <= booking_date <= last_complete_end
            and base_amount != 0
        ):
            category = category_key or "uncategorized"
            spending[category] = spending.get(category, 0) + base_amount

    monthly = [
        MonthlyFlow(
            month=label,
            income_minor=monthly_map[label]["income"],
            expenses_minor=monthly_map[label]["expenses"],
            net_minor=monthly_map[label]["income"] - monthly_map[label]["expenses"],
        )
        for label in month_labels
    ]

    positive_spending = {c: v for c, v in spending.items() if v > 0}
    spending_total = sum(positive_spending.values())
    spending_rows = [
        CategorySpend(
            category=category,
            amount_minor=amount,
            share_pct=_pct(amount, spending_total),
        )
        for category, amount in sorted(
            positive_spending.items(), key=lambda kv: (-kv[1], kv[0])
        )
    ]

    current_month_start = month_start(as_of)
    distinct_dates = session.scalars(
        select(Transaction.booking_date)
        .where(
            Transaction.workspace_id == workspace.id,
            Transaction.status == "committed",
            Transaction.booking_date < current_month_start,
        )
        .distinct()
    ).all()
    data_months = {month_label(d) for d in distinct_dates}
    return monthly, spending_rows, len(data_months)


def _build_goals(
    session: Session, workspace: Workspace, as_of: date, fx: _FxResolver
) -> list[GoalView]:
    goals = session.scalars(
        select(Goal)
        .where(Goal.workspace_id == workspace.id)
        .order_by(Goal.target_date.asc(), Goal.id.asc())
    ).all()
    result: list[GoalView] = []
    for goal in goals:
        target_base, _ = fx.convert(goal.target_amount_minor, goal.currency, as_of)
        saved_base, _ = fx.convert(goal.current_saved_minor, goal.currency, as_of)
        month_diff = (
            (goal.target_date.year - as_of.year) * 12
            + (goal.target_date.month - as_of.month)
        )
        months_remaining = max(0, month_diff)
        share = _ratio(goal.current_saved_minor, goal.target_amount_minor)
        additional = max(0, target_base - saved_base)
        # Additional saving needed per month; use at least one remaining month.
        divisor = max(1, months_remaining)
        required_monthly = (additional + divisor - 1) // divisor if additional else 0
        result.append(
            GoalView(
                goal_id=goal.id,
                name=goal.name,
                target_amount_minor=goal.target_amount_minor,
                currency=goal.currency,
                target_date=goal.target_date.isoformat(),
                current_saved_minor=goal.current_saved_minor,
                monthly_contribution_minor=goal.monthly_contribution_minor,
                target_base_minor=target_base,
                current_saved_base_minor=saved_base,
                share=share,
                months_remaining=months_remaining,
                required_monthly_minor=required_monthly,
            )
        )
    return result


def _build_recurring(
    session: Session, workspace_id: str, as_of: date, fx: _FxResolver
) -> list[RecurringView]:
    existing_count = session.scalar(
        select(func.count()).select_from(RecurringItem).where(
            RecurringItem.workspace_id == workspace_id
        )
    )
    views: list[RecurringView] = []
    if existing_count:
        items = refresh_recurring_items(session, workspace_id, as_of)
        for item in items:
            base_average, _ = fx.convert(int(item.average_amount_minor), item.currency, as_of)
            views.append(
                RecurringView(
                    item_id=item.id,
                    merchant_key=item.merchant_key,
                    display_name=item.display_name,
                    category=item.category,
                    cadence=item.cadence,
                    average_amount_minor=item.average_amount_minor,
                    currency=item.currency,
                    occurrence_count=item.occurrence_count,
                    confidence=item.confidence,
                    status=item.status,
                    last_seen_date=item.last_seen_date.isoformat() if item.last_seen_date else None,
                    next_expected_date=(
                        item.next_expected_date.isoformat() if item.next_expected_date else None
                    ),
                    average_amount_base_minor=base_average,
                    monthly_equivalent_base_minor=monthly_equivalent_minor(
                        item.cadence, base_average
                    ),
                )
            )
        return views

    # No persisted rows yet: compute read-only candidates (no writes).
    candidates = detect_recurring_candidates(session, workspace_id, as_of)
    for candidate in candidates:
        base_average, _ = fx.convert(
            int(candidate["average_amount_minor"]), candidate["currency"], as_of
        )
        views.append(
            RecurringView(
                item_id=candidate["item_id"],
                merchant_key=candidate["merchant_key"],
                display_name=candidate["display_name"],
                category=candidate["category"],
                cadence=candidate["cadence"],
                average_amount_minor=int(candidate["average_amount_minor"]),
                currency=candidate["currency"],
                occurrence_count=int(candidate["occurrence_count"]),
                confidence=float(candidate["confidence"]),
                status="suspected",
                last_seen_date=(
                    candidate["last_seen_date"].isoformat()
                    if candidate["last_seen_date"] is not None
                    else None
                ),
                next_expected_date=(
                    candidate["next_expected_date"].isoformat()
                    if candidate["next_expected_date"] is not None
                    else None
                ),
                average_amount_base_minor=base_average,
                monthly_equivalent_base_minor=monthly_equivalent_minor(
                    candidate["cadence"], base_average
                ),
            )
        )
    return views


def _build_market(
    session: Session, workspace: Workspace, as_of: date, settings: Settings
) -> dict[str, Any]:
    snapshot = session.scalars(
        select(MarketSnapshot)
        .where(MarketSnapshot.effective_date <= as_of)
        .order_by(
            MarketSnapshot.effective_date.desc(),
            MarketSnapshot.fetched_at.desc(),
            MarketSnapshot.created_at.desc(),
            MarketSnapshot.id.desc(),
        )
        .limit(1)
    ).first()
    if snapshot is not None:
        snapshot_date = snapshot.effective_date.isoformat()
        fetched_at = snapshot.fetched_at.isoformat()
        market_stale = is_stale_date(
            snapshot.fetched_at.date(), as_of, settings.market_stale_hours
        ) or is_stale_date(snapshot.effective_date, as_of, settings.market_stale_hours)
        payload = snapshot.payload or {}
        raw_policy = payload.get("policy_rate_percent")
        if raw_policy is None:
            raw_policy = payload.get("policy_rate")
        try:
            policy_rate = float(raw_policy) if raw_policy is not None else None
        except (TypeError, ValueError):
            policy_rate = None
    else:
        snapshot_date = None
        fetched_at = None
        market_stale = True
        policy_rate = None

    if policy_rate is None:
        rate_regime = None
    elif policy_rate < 1.0:
        rate_regime = "low"
    elif policy_rate < 3.0:
        rate_regime = "moderate"
    else:
        rate_regime = "high"

    latest_fx = latest_rate_date(session, workspace.base_currency, as_of=as_of)
    if latest_fx is None:
        fx_stale = True
    else:
        fx_stale = is_stale_date(latest_fx, as_of, settings.market_stale_hours)

    return {
        "snapshot_date": snapshot_date,
        "snapshot_fetched_at": fetched_at,
        "market_stale": market_stale,
        "policy_rate_percent": policy_rate,
        "rate_regime": rate_regime,
        "fx_latest_date": latest_fx.isoformat() if latest_fx else None,
        "fx_stale": fx_stale,
    }


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------


def build_financial_snapshot(
    session: Session,
    workspace: Workspace | str,
    *,
    as_of: date | datetime | str | None = None,
    settings: Settings | None = None,
) -> FinancialSnapshot:
    """Build the complete deterministic financial snapshot.

    See ``docs/ledger-engine-notes.md`` for the exact field definitions and the
    documented graceful-degradation rules for missing FX/prices.
    """
    resolved_settings = resolve_settings(settings)
    as_of_date = resolve_as_of(as_of, resolved_settings)
    workspace_obj = resolve_workspace(session, workspace)
    workspace_id = workspace_obj.id
    base_currency = workspace_obj.base_currency
    warnings: set[str] = set()

    fx = _FxResolver(session, base_currency, resolved_settings)
    accounts = _build_accounts(session, workspace_obj, as_of_date, fx)
    holdings = _build_holdings(session, workspace_obj, as_of_date, fx)
    monthly, spending_by_category, historical_months = _build_monthly(
        session, workspace_obj, as_of_date, fx
    )
    goals = _build_goals(session, workspace_obj, as_of_date, fx)
    recurring = _build_recurring(session, workspace_id, as_of_date, fx)
    market = _build_market(session, workspace_obj, as_of_date, resolved_settings)

    total_holdings_minor = sum(h.value_base_minor for h in holdings)
    total_assets_minor = (
        sum(a.base_balance_minor for a in accounts if a.kind == "asset") + total_holdings_minor
    )
    total_liabilities_minor = -sum(
        a.base_balance_minor for a in accounts if a.kind == "liability"
    )
    liquid_funds_minor = sum(
        a.base_balance_minor
        for a in accounts
        if a.kind == "asset" and a.subtype in LIQUID_SUBTYPES
    )
    net_worth_minor = total_assets_minor - total_liabilities_minor

    trailing_slice = monthly[-TRAILING_MONTHS:]
    trailing_income = _median_int([m.income_minor for m in trailing_slice])
    trailing_expenses = _median_int([m.expenses_minor for m in trailing_slice])
    trailing_net = _median_int([m.net_minor for m in trailing_slice])

    ledger_transaction_count = int(
        session.scalar(
            select(func.count())
            .select_from(Transaction)
            .where(
                Transaction.workspace_id == workspace_id,
                Transaction.status == "committed",
            )
        )
        or 0
    )

    warnings.update(fx.warnings)
    if market["snapshot_date"] is None:
        warnings.add("no_market_snapshot")
    elif market["market_stale"]:
        warnings.add("market_snapshot_stale")
    if market["fx_latest_date"] is None:
        warnings.add("fx_rates_missing")
    elif market["fx_stale"]:
        warnings.add("fx_rates_stale")

    return FinancialSnapshot(
        workspace_id=workspace_id,
        as_of=as_of_date,
        base_currency=base_currency,
        risk_profile=workspace_obj.risk_profile,
        accounts=accounts,
        total_assets_minor=total_assets_minor,
        total_liabilities_minor=total_liabilities_minor,
        total_holdings_minor=total_holdings_minor,
        liquid_funds_minor=liquid_funds_minor,
        net_worth_minor=net_worth_minor,
        monthly=monthly,
        trailing_months=TRAILING_MONTHS,
        trailing_income_median_minor=trailing_income,
        trailing_expenses_median_minor=trailing_expenses,
        trailing_net_median_minor=trailing_net,
        spending_by_category=spending_by_category,
        holdings=holdings,
        goals=goals,
        recurring=recurring,
        historical_months_available=historical_months,
        market=market,
        warnings=sorted(warnings),
        ledger_transaction_count=ledger_transaction_count,
    )
