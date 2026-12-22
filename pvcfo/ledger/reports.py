"""API-shaped read views built from the canonical snapshot and ledger tables.

Exact keys follow ``docs/api-contract.md``; extra keys are additive.  These
functions are read-only (the snapshot itself may refresh recurring items when
they already exist) and never commit.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from pvcfo.core.categories import label_for, normalise_category
from pvcfo.core.money import format_minor
from pvcfo.core.timeutil import parse_date
from pvcfo.db.models import (
    Account,
    Evidence,
    FxRate,
    Transaction,
    Workspace,
)
from pvcfo.ledger.fx import is_stale_date, latest_rate_date
from pvcfo.ledger.snapshot import (
    build_financial_snapshot,
    resolve_as_of,
    resolve_settings,
    resolve_workspace,
)
from pvcfo.ledger.types import FinancialSnapshot


def _parse_date_param(value: date | datetime | str | None, field: str = "date") -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return parse_date(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def _snapshot_stale(snapshot: FinancialSnapshot) -> bool:
    """True when a valuation input affecting included assets is stale."""
    if any(account.fx_stale for account in snapshot.accounts):
        return True
    if any(holding.fx_stale or holding.price_stale for holding in snapshot.holdings):
        return True
    return bool(snapshot.holdings and snapshot.market.get("market_stale", True))


account_view_item = None  # assigned after definition for cross-module reuse


def _account_item(account: Any) -> dict[str, Any]:
    display = -account.base_balance_minor if account.is_liability else account.base_balance_minor
    return {
        "id": account.account_id,
        "name": account.name,
        "kind": account.kind,
        "subtype": account.subtype,
        "currency": account.currency,
        "institution": account.institution,
        "asset_class": account.asset_class,
        "is_liability": account.is_liability,
        "identifier_masked": account.identifier_masked,
        "balance_minor": account.balance_minor,
        "balance_base_minor": account.base_balance_minor,
        "balance_display_minor": display,
        "amount_owed_base_minor": account.amount_owed_base_minor,
        "fx_rate": account.fx_rate,
        "fx_date": account.fx_date,
        "fx_stale": account.fx_stale,
    }


account_view_item = _account_item
snapshot_is_stale = _snapshot_stale


def get_accounts_view(
    session: Session,
    workspace: Workspace | str,
    *,
    as_of: date | datetime | str | None = None,
    settings: Any | None = None,
) -> dict[str, Any]:
    """`/v1/accounts` shape: user accounts, balances and totals."""
    resolved_settings = resolve_settings(settings)
    as_of_date = resolve_as_of(as_of, resolved_settings)
    workspace_obj = resolve_workspace(session, workspace)
    snapshot = build_financial_snapshot(
        session, workspace_obj, as_of=as_of_date, settings=resolved_settings
    )
    accounts = [_account_item(account) for account in snapshot.accounts]
    return {
        "accounts": accounts,
        "totals": {
            "assets_minor": snapshot.total_assets_minor,
            "liabilities_minor": snapshot.total_liabilities_minor,
            "net_worth_minor": snapshot.net_worth_minor,
            "base_currency": snapshot.base_currency,
            "as_of": snapshot.as_of.isoformat(),
            "stale": _snapshot_stale(snapshot),
            "warnings": list(snapshot.warnings),
        },
    }


# The engineering contract also refers to ``list_accounts_view``.
list_accounts_view = get_accounts_view


def list_transactions_view(
    session: Session,
    workspace: Workspace | str,
    *,
    account_id: str | None = None,
    category: str | None = None,
    date_from: date | datetime | str | None = None,
    date_to: date | datetime | str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
    as_of: date | datetime | str | None = None,
) -> dict[str, Any]:
    """`/v1/transactions` shape with account/category/date/text filters."""
    workspace_obj = resolve_workspace(session, workspace)
    workspace_id = workspace_obj.id
    start = _parse_date_param(date_from, "date_from")
    end = _parse_date_param(date_to, "date_to")
    cutoff = _parse_date_param(as_of, "as_of")
    try:
        limit_int = int(limit)
    except (TypeError, ValueError):
        limit_int = 50
    limit_int = max(1, min(500, limit_int))
    try:
        offset_int = max(0, int(offset))
    except (TypeError, ValueError):
        offset_int = 0

    conditions = [
        Transaction.workspace_id == workspace_id,
        Transaction.status == "committed",
    ]
    if account_id:
        conditions.append(Transaction.account_id == account_id)
    if category:
        conditions.append(Transaction.category == (normalise_category(category) if category not in {c for c in ("transfer", "opening_balance", "fx_clearing")} else category))
    if start is not None:
        conditions.append(Transaction.booking_date >= start)
    if end is not None:
        conditions.append(Transaction.booking_date <= end)
    if cutoff is not None:
        conditions.append(Transaction.booking_date <= cutoff)
    if q and q.strip():
        pattern = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        conditions.append(
            or_(
                Transaction.counterparty_name.ilike(pattern, escape="\\"),
                Transaction.description.ilike(pattern, escape="\\"),
                Transaction.reference.ilike(pattern, escape="\\"),
                Transaction.external_tx_id.ilike(pattern, escape="\\"),
                Transaction.category.ilike(pattern, escape="\\"),
            )
        )

    total = int(
        session.scalar(select(func.count()).select_from(Transaction).where(*conditions)) or 0
    )
    rows = session.execute(
        select(Transaction, Account.name)
        .join(Account, Transaction.account_id == Account.id)
        .where(*conditions)
        .order_by(
            Transaction.booking_date.desc(),
            Transaction.created_at.desc(),
            Transaction.id.desc(),
        )
        .limit(limit_int)
        .offset(offset_int)
    ).all()

    ids = [transaction.id for transaction, _ in rows]
    evidence_counts: dict[str, int] = {}
    if ids:
        evidence_rows = session.execute(
            select(Evidence.transaction_id, func.count())
            .where(
                Evidence.workspace_id == workspace_id,
                Evidence.transaction_id.in_(ids),
            )
            .group_by(Evidence.transaction_id)
        ).all()
        evidence_counts = {transaction_id: int(count) for transaction_id, count in evidence_rows}

    items: list[dict[str, Any]] = []
    for transaction, account_name in rows:
        items.append(
            {
                "id": transaction.id,
                "account_id": transaction.account_id,
                "account_name": account_name,
                "booking_date": transaction.booking_date.isoformat(),
                "value_date": (
                    transaction.value_date.isoformat() if transaction.value_date else None
                ),
                "amount_minor": transaction.amount_minor,
                "currency": transaction.currency,
                "amount_formatted": format_minor(transaction.amount_minor, transaction.currency),
                "category": transaction.category,
                "category_label": label_for(transaction.category),
                "counterparty_name": transaction.counterparty_name,
                "reference": transaction.reference,
                "description": transaction.description,
                "external_tx_id": transaction.external_tx_id,
                "source_kind": transaction.source_kind,
                "document_id": transaction.document_id,
                "evidence_count": evidence_counts.get(transaction.id, 0),
                "category_source": transaction.category_source,
                "category_confidence": transaction.category_confidence,
                "revision": transaction.revision,
                "transfer_group_id": transaction.transfer_group_id,
            }
        )
    return {"items": items, "total": total, "limit": limit_int, "offset": offset_int}


def get_ledger_snapshot_view(
    session: Session,
    workspace: Workspace | str,
    *,
    as_of: date | datetime | str | None = None,
    settings: Any | None = None,
) -> dict[str, Any]:
    """`/v1/ledger/snapshot` shape: full snapshot, digest and aliases."""
    resolved_settings = resolve_settings(settings)
    as_of_date = resolve_as_of(as_of, resolved_settings)
    workspace_obj = resolve_workspace(session, workspace)
    snapshot = build_financial_snapshot(
        session, workspace_obj, as_of=as_of_date, settings=resolved_settings
    )
    view = snapshot.to_dict()
    view["digest"] = snapshot.digest
    view["snapshot_digest"] = snapshot.digest
    view["snapshot"] = snapshot.to_dict()
    view["balances"] = view["accounts"]
    return view


def get_fx_view(
    session: Session,
    workspace: Workspace | str,
    *,
    as_of: date | datetime | str | None = None,
    settings: Any | None = None,
) -> dict[str, Any]:
    """`/v1/fx` shape: latest stored pair per direction and explicit staleness."""
    resolved_settings = resolve_settings(settings)
    as_of_date = resolve_as_of(as_of, resolved_settings)
    workspace_obj = resolve_workspace(session, workspace)
    base = workspace_obj.base_currency

    rows = session.scalars(
        select(FxRate)
        .where(FxRate.as_of_date <= as_of_date)
        .order_by(
            FxRate.base_currency.asc(),
            FxRate.quote_currency.asc(),
            FxRate.as_of_date.asc(),
            FxRate.fetched_at.asc(),
            FxRate.source.asc(),
        )
    ).all()
    latest_per_pair: dict[tuple[str, str], FxRate] = {}
    for row in rows:
        latest_per_pair[(row.base_currency, row.quote_currency)] = row

    rates: list[dict[str, Any]] = []
    for (base_currency, quote_currency), row in sorted(latest_per_pair.items()):
        rates.append(
            {
                "base": base_currency,
                "quote": quote_currency,
                "rate": float(row.rate_micros) / 100_000_000,
                "rate_micros": row.rate_micros,
                "as_of_date": row.as_of_date.isoformat(),
                "source": row.source,
                "fetched_at": row.fetched_at.isoformat(),
                "stale": is_stale_date(
                    row.as_of_date, as_of_date, resolved_settings.market_stale_hours
                ),
                "direct": True,
            }
        )

    latest = latest_rate_date(session, base, as_of=as_of_date)
    stale = latest is None or is_stale_date(
        latest, as_of_date, resolved_settings.market_stale_hours
    )
    warnings: list[str] = []
    if latest is None:
        warnings.append("fx_rates_missing")
    elif stale:
        warnings.append("fx_rates_stale")
    return {
        "base_currency": base,
        "as_of": as_of_date.isoformat(),
        "latest_date": latest.isoformat() if latest else None,
        "stale": stale,
        "threshold_days": __import__("math").ceil(resolved_settings.market_stale_hours / 24),
        "rates": rates,
        "warnings": warnings,
    }


def get_goals_view(
    session: Session,
    workspace: Workspace | str,
    *,
    as_of: date | datetime | str | None = None,
    settings: Any | None = None,
) -> dict[str, Any]:
    """`/v1/goals` shape: goals with base-currency progress and required saving."""
    resolved_settings = resolve_settings(settings)
    as_of_date = resolve_as_of(as_of, resolved_settings)
    workspace_obj = resolve_workspace(session, workspace)
    snapshot = build_financial_snapshot(
        session, workspace_obj, as_of=as_of_date, settings=resolved_settings
    )
    goals = [asdict(goal) for goal in snapshot.goals]
    return {
        "goals": goals,
        "count": len(goals),
        "as_of": snapshot.as_of.isoformat(),
        "base_currency": snapshot.base_currency,
        "warnings": list(snapshot.warnings),
    }
