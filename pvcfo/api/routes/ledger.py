"""Accounts, overview, ledger snapshot, transactions, FX, portfolio and goals."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pvcfo.api.deps import app_settings, auth_context, auth_with_csrf, get_session
from pvcfo.api.helpers import actor_of, workspace_for
from pvcfo.audit.service import append_audit_event
from pvcfo.config import Settings
from pvcfo.core.categories import ALL_CATEGORIES, label_for
from pvcfo.core.errors import NotFoundError, ValidationError
from pvcfo.core.money import format_minor, normalise_currency
from pvcfo.core.timeutil import parse_date
from pvcfo.db.models import Account, Evidence, Goal, Transaction

router = APIRouter(tags=["ledger"])


def _parse_date(value: str | None, field: str) -> date | None:
    if not value:
        return None
    try:
        return parse_date(value)
    except ValueError as exc:
        raise ValidationError(f"{field} must be an ISO date", details={"field": field}) from exc


@router.get("/v1/accounts")
async def accounts(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.ledger.reports import get_accounts_view

    workspace = workspace_for(session, settings, context.workspace_id)
    return get_accounts_view(session, workspace, as_of=settings.as_of, settings=settings)


@router.get("/v1/overview")
async def overview(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.engine.overview import build_overview

    workspace = workspace_for(session, settings, context.workspace_id)
    return build_overview(session, workspace, as_of=settings.as_of, settings=settings)


@router.get("/v1/ledger/snapshot")
async def ledger_snapshot(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.ledger.reports import get_ledger_snapshot_view

    workspace = workspace_for(session, settings, context.workspace_id)
    return get_ledger_snapshot_view(session, workspace, as_of=settings.as_of, settings=settings)


@router.get("/v1/transactions")
async def transactions(
    account_id: str | None = None,
    category: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.ledger.reports import list_transactions_view

    workspace = workspace_for(session, settings, context.workspace_id)
    return list_transactions_view(
        session,
        workspace,
        account_id=account_id,
        category=category,
        date_from=_parse_date(date_from, "date_from"),
        date_to=_parse_date(date_to, "date_to"),
        q=q,
        limit=min(max(limit, 1), 500),
        offset=max(offset, 0),
        as_of=settings.as_of,
    )


class TransactionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str | None = None
    counterparty_name: str | None = Field(default=None, max_length=240)
    reference: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=500)


def _transaction_item(session: Session, workspace_id: str, tx: Transaction) -> dict[str, Any]:
    account = session.get(Account, tx.account_id)
    evidence_count = int(
        session.scalar(
            select(func.count())
            .select_from(Evidence)
            .where(Evidence.workspace_id == workspace_id, Evidence.transaction_id == tx.id)
        )
        or 0
    )
    return {
        "id": tx.id,
        "account_id": tx.account_id,
        "account_name": account.name if account else None,
        "booking_date": tx.booking_date.isoformat(),
        "value_date": tx.value_date.isoformat() if tx.value_date else None,
        "amount_minor": tx.amount_minor,
        "currency": tx.currency,
        "amount_formatted": format_minor(tx.amount_minor, tx.currency),
        "category": tx.category,
        "category_label": label_for(tx.category),
        "counterparty_name": tx.counterparty_name,
        "reference": tx.reference,
        "description": tx.description,
        "external_tx_id": tx.external_tx_id,
        "source_kind": tx.source_kind,
        "document_id": tx.document_id,
        "evidence_count": evidence_count,
        "category_source": tx.category_source,
        "category_confidence": tx.category_confidence,
        "revision": tx.revision,
        "transfer_group_id": tx.transfer_group_id,
    }


@router.patch("/v1/transactions/{transaction_id}")
async def patch_transaction(
    transaction_id: str,
    payload: TransactionPatch,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    from pvcfo.ledger.service import correct_transaction

    workspace = workspace_for(session, settings, context.workspace_id)
    tx = session.get(Transaction, transaction_id)
    if tx is None or tx.workspace_id != workspace.id:
        raise NotFoundError("Transaction not found")
    if payload.category is not None and payload.category not in ALL_CATEGORIES:
        raise ValidationError("Unknown category", details={"category": payload.category})
    if payload.category in {"transfer", "opening_balance", "fx_clearing"} and payload.category != tx.category:
        raise ValidationError("This category cannot be set through a metadata correction")
    changed_fields = [
        name
        for name in ("category", "counterparty_name", "reference", "description")
        if getattr(payload, name) is not None
    ]
    if not changed_fields:
        raise ValidationError("No mutable fields supplied")
    corrected = correct_transaction(
        session,
        workspace.id,
        transaction_id,
        category=payload.category,
        counterparty_name=payload.counterparty_name,
        reference=payload.reference,
        description=payload.description,
        actor=actor_of(context),
        reason=payload.reason,
    )
    append_audit_event(
        session,
        workspace.id,
        "ledger.transaction_corrected",
        correlation_id=corrected.id,
        actor=actor_of(context),
        payload={
            "transaction_id": corrected.id,
            "changed_fields": changed_fields,
            "revision": corrected.revision,
            "reason_provided": bool(payload.reason),
        },
        settings=settings,
    )
    session.commit()
    item = _transaction_item(session, workspace.id, corrected)
    return {"item": item, **item}


@router.get("/v1/fx")
async def fx_rates(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.ledger.reports import get_fx_view

    workspace = workspace_for(session, settings, context.workspace_id)
    return get_fx_view(session, workspace, as_of=settings.as_of, settings=settings)


@router.get("/v1/portfolio")
async def portfolio(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.engine.portfolio import build_portfolio_view

    workspace = workspace_for(session, settings, context.workspace_id)
    return build_portfolio_view(session, workspace, as_of=settings.as_of, settings=settings)


@router.get("/v1/goals")
async def goals(
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_context),
) -> dict:
    from pvcfo.ledger.reports import get_goals_view

    workspace = workspace_for(session, settings, context.workspace_id)
    return get_goals_view(session, workspace, as_of=settings.as_of, settings=settings)


class GoalCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=160)
    target_amount_minor: int = Field(gt=0)
    currency: str = "EUR"
    target_date: str
    current_saved_minor: int = Field(default=0, ge=0)
    monthly_contribution_minor: int = Field(default=0, ge=0)


@router.post("/v1/goals", status_code=201)
async def create_goal(
    payload: GoalCreate,
    session: Session = Depends(get_session),
    settings: Settings = Depends(app_settings),
    context=Depends(auth_with_csrf),
) -> dict:
    workspace = workspace_for(session, settings, context.workspace_id)
    try:
        currency = normalise_currency(payload.currency)
        target_date = parse_date(payload.target_date)
    except ValueError as exc:
        raise ValidationError("Invalid goal currency or target date") from exc
    goal = Goal(
        id=__import__("uuid").uuid4().hex,
        workspace_id=workspace.id,
        name=payload.name,
        target_amount_minor=payload.target_amount_minor,
        currency=currency,
        target_date=target_date,
        current_saved_minor=payload.current_saved_minor,
        monthly_contribution_minor=payload.monthly_contribution_minor,
    )
    session.add(goal)
    session.flush()
    append_audit_event(
        session,
        workspace.id,
        "goal.created",
        correlation_id=goal.id,
        actor=actor_of(context),
        payload={
            "goal_id": goal.id,
            "target_amount_minor": goal.target_amount_minor,
            "currency": goal.currency,
            "target_date": goal.target_date.isoformat(),
        },
        settings=settings,
    )
    session.commit()
    from pvcfo.ledger.reports import get_goals_view

    return get_goals_view(session, workspace, as_of=settings.as_of, settings=settings)
