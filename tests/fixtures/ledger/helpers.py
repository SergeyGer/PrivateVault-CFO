"""Reusable temporary-database helpers for ledger/engine unit tests.

Tests use fresh SQLite files, ``reload_settings``/``reset_engines`` and the
public ledger service to create accounts/transactions.  No production database
or environment configuration is touched after cleanup.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from pvcfo.config import Settings, get_settings, reload_settings
from pvcfo.db.models import Account
from pvcfo.db.session import ensure_default_workspace, get_sessionmaker, init_db, reset_engines
from pvcfo.ledger import service

_MANAGED_ENV = (
    "PVC_FO_DATABASE_URL",
    "PVC_FO_AS_OF_DATE",
    "PVC_FO_BASE_CURRENCY",
    "PVC_FO_RISK_PROFILE",
    "PVC_FO_WORKSPACE_ID",
    "PVC_FO_WORKSPACE_NAME",
    "PVC_FO_PROFILE",
    "PVC_FO_DEMO_MODE",
    "PVC_FO_MARKET_STALE_HOURS",
    "PVC_FO_MARKET_FIXTURE_PATH",
    "PVC_FO_SYNTHETIC_DIR",
)


@dataclass
class TempEnv:
    settings: Settings
    factory: sessionmaker[Session]
    workspace_id: str
    database_url: str

    def new_session(self) -> Session:
        return self.factory()

    @contextmanager
    def session(self) -> Iterator[Session]:
        session = self.factory()
        try:
            yield session
        finally:
            session.close()


@contextmanager
def temp_env(
    tmp_path: Path,
    *,
    as_of: str = "2026-12-22",
    base_currency: str = "EUR",
    risk_profile: str = "conservative",
    workspace_id: str = "default",
    database_name: str = "pvcfo_test.db",
    env: dict[str, Any] | None = None,
) -> Iterator[TempEnv]:
    path = Path(tmp_path) / database_name
    values: dict[str, str] = {
        "PVC_FO_DATABASE_URL": f"sqlite:///{path}",
        "PVC_FO_AS_OF_DATE": as_of,
        "PVC_FO_BASE_CURRENCY": base_currency,
        "PVC_FO_RISK_PROFILE": risk_profile,
        "PVC_FO_WORKSPACE_ID": workspace_id,
        "PVC_FO_WORKSPACE_NAME": "Personal",
        "PVC_FO_PROFILE": "local",
        "PVC_FO_DEMO_MODE": "false",
        "PVC_FO_MARKET_STALE_HOURS": "72",
    }
    for key, value in (env or {}).items():
        values[key if key.startswith("PVC_FO_") else f"PVC_FO_{key}"] = str(value)
    previous = {key: os.environ.get(key) for key in set(values) | set(_MANAGED_ENV)}
    os.environ.update(values)
    reset_engines()
    reload_settings()
    settings = get_settings()
    init_db(settings)
    with settings_session(settings) as session:
        ensure_default_workspace(session, settings)
        session.commit()
    temp = TempEnv(
        settings=settings,
        factory=get_sessionmaker(settings),
        workspace_id=settings.workspace_id,
        database_url=settings.sqlalchemy_url,
    )
    try:
        yield temp
    finally:
        reset_engines()
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        reload_settings()
        reset_engines()


@contextmanager
def settings_session(settings: Settings) -> Iterator[Session]:
    from pvcfo.db.session import get_sessionmaker as factory_for

    session = factory_for(settings)()
    try:
        yield session
    finally:
        session.close()


def make_account(
    session: Session,
    workspace_id: str = "default",
    *,
    name: str = "Giro",
    kind: str = "asset",
    subtype: str = "checking",
    currency: str = "EUR",
    institution: str | None = "Test Bank",
    asset_class: str | None = None,
    identifier_hash: str | None = None,
    identifier_masked: str | None = None,
) -> Account:
    return service.create_user_account(
        session,
        workspace_id,
        name=name,
        kind=kind,
        subtype=subtype,
        currency=currency,
        institution=institution,
        asset_class=asset_class,
        identifier_hash=identifier_hash,
        identifier_masked=identifier_masked,
    )


def post(
    session: Session,
    workspace_id: str,
    account: Account,
    booking_date: Any,
    amount_minor: int,
    category: str,
    **kwargs: Any,
):
    return service.post_transaction(
        session,
        workspace_id,
        account=account,
        booking_date=booking_date,
        amount_minor=amount_minor,
        currency=kwargs.pop("currency", account.currency),
        category=category,
        **kwargs,
    )


def count_rows(session: Session, model: Any, **filters: Any) -> int:
    from sqlalchemy import func, select

    statement = select(func.count()).select_from(model)
    for key, value in filters.items():
        statement = statement.where(getattr(model, key) == value)
    return int(session.scalar(statement) or 0)


def commit(session: Session) -> None:
    session.commit()
