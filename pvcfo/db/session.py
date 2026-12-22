"""Database engine, session and bootstrap helpers.

SQLite is the zero-dependency local/test backend; PostgreSQL (via psycopg) is
the authoritative deployment backend.  Both are used through the same
SQLAlchemy models and the same migration-free schema bootstrap
(``create_all``).  Advisory/budget tables for the gateway live in a separate
database created by ``pvcfo.gateway.store``.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from pvcfo.config import Settings, get_settings
from pvcfo.db.base import Base
from pvcfo.db.models import Workspace

_engine_lock = threading.Lock()
_engines: dict[str, Engine] = {}
_sessionmakers: dict[str, sessionmaker[Session]] = {}


def _sqlite_path(url: str) -> str | None:
    prefix = "sqlite:///"
    if url.startswith(prefix):
        return url[len(prefix) :]
    return None


def create_engine_for_url(url: str, *, echo: bool = False) -> Engine:
    kwargs: dict = {"echo": echo, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        path = _sqlite_path(url)
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if path == ":memory:" or url in {"sqlite://", "sqlite+pysqlite:///:memory:"}:
            kwargs["poolclass"] = StaticPool
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
            cursor = dbapi_connection.cursor()
            try:
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.execute("PRAGMA synchronous=NORMAL")
            finally:
                cursor.close()

        return engine
    return create_engine(url, **kwargs)


def get_engine(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    url = settings.sqlalchemy_url
    with _engine_lock:
        engine = _engines.get(url)
        if engine is None:
            engine = create_engine_for_url(url)
            _engines[url] = engine
        return engine


def get_sessionmaker(settings: Settings | None = None) -> sessionmaker[Session]:
    settings = settings or get_settings()
    url = settings.sqlalchemy_url
    with _engine_lock:
        factory = _sessionmakers.get(url)
        if factory is None:
            engine = _engines.get(url)
            if engine is None:
                engine = create_engine_for_url(url)
                _engines[url] = engine
            factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
            _sessionmakers[url] = factory
        return factory


def reset_engines() -> None:
    """Dispose cached engines (tests switch database URLs between cases)."""
    global _engines, _sessionmakers
    with _engine_lock:
        for engine in _engines.values():
            engine.dispose()
        _engines = {}
        _sessionmakers = {}


def init_db(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    engine = get_engine(settings)
    Base.metadata.create_all(engine)
    return engine


@contextmanager
def session_scope(settings: Settings | None = None) -> Iterator[Session]:
    factory = get_sessionmaker(settings)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def ensure_default_workspace(session: Session, settings: Settings | None = None) -> Workspace:
    settings = settings or get_settings()
    workspace = session.get(Workspace, settings.workspace_id)
    if workspace is None:
        workspace = Workspace(
            id=settings.workspace_id,
            name=settings.workspace_name,
            base_currency=settings.base_currency,
            risk_profile=settings.risk_profile,
            is_demo=settings.demo_mode or settings.profile == "demo",
        )
        session.add(workspace)
        session.flush()
    else:
        if settings.demo_mode or settings.profile == "demo":
            workspace.is_demo = True
        workspace.risk_profile = settings.risk_profile
        workspace.base_currency = settings.base_currency
    return workspace


def bootstrap_database(settings: Settings | None = None, *, seed: bool = False) -> None:
    """Create schema and the default workspace.  Idempotent."""
    settings = settings or get_settings()
    engine = init_db(settings)
    with session_scope(settings) as session:
        ensure_default_workspace(session, settings)
    if seed:
        from pvcfo.demo.seed import seed_demo_data

        seed_demo_data(settings=settings, engine=engine)


def database_ready(settings: Settings | None = None) -> bool:
    settings = settings or get_settings()
    try:
        engine = get_engine(settings)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:  # noqa: BLE001 - readiness must never raise
        return False
