"""Isolated gateway persistence: consents, decisions, disclosure budget, audit.

The Financial Privacy Gateway owns a *separate* database (SQLite by default,
PostgreSQL compatible) with its own SQLAlchemy metadata and engine cache.  No
ledger tables, ledger sessions or ledger credentials are imported or used.
The only shared contract is the canonical JSON/hash helper.

Tables
------
``gw_consents``            registered consent records keyed by ``jti``
``gw_decisions``           full decision state, digests, provider info, capture metadata
``gw_disclosure_records``  one rolling disclosure record per (workspace, purpose, DTO digest)
``gw_disclosure_uses``     append-only reservation log used for rolling window counts
``gw_disclosure_budgets``  lock row serialising reservations per (workspace, purpose)
``gw_policy_events``       hash-chained audit events (consent changes, decisions)
``gw_audit_head``          single-row head pointer of the hash chain
``gw_audit_checkpoints``   optional signed checkpoints of the audit head
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    create_engine,
    event,
    func,
    select,
    text,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from pvcfo.config import Settings, get_settings
from pvcfo.core.canonical import new_id, sha256_json
from pvcfo.core.timeutil import utcnow
from pvcfo.gateway.clock import iso_utc, to_naive_utc

GENESIS_HASH = "0" * 64

_engine_lock = threading.Lock()
_engines: dict[str, Engine] = {}
_sessionmakers: dict[str, sessionmaker[Session]] = {}

# Serialises short DB write transactions in-process (SQLite has a single writer;
# PostgreSQL deployments additionally take row locks on budget/audit head rows).
_write_lock = threading.RLock()


class GatewayBase(DeclarativeBase):
    """Own metadata; deliberately independent from ``pvcfo.db.base.Base``."""


class ConsentRecord(GatewayBase):
    __tablename__ = "gw_consents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    jti: Mapped[str] = mapped_column(String(256), unique=True, nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    policy_id: Mapped[str] = mapped_column(String(128), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    mode: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(128), nullable=False)
    destination_id: Mapped[str] = mapped_column(String(128), nullable=False)
    intent: Mapped[str] = mapped_column(String(128), nullable=False)
    dto_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    snapshot_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    scope: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DecisionRecord(GatewayBase):
    __tablename__ = "gw_decisions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    profile_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    purpose: Mapped[str] = mapped_column(String(128), nullable=False)
    policy_id: Mapped[str] = mapped_column(String(128), nullable=False)
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    policy_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    mode: Mapped[str | None] = mapped_column(String(64), nullable=True)
    destination_id: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    intent: Mapped[str | None] = mapped_column(String(128), nullable=True)
    dto_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    snapshot_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    reasons: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    decision_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    consent_jti: Mapped[str | None] = mapped_column(String(256), nullable=True)
    request_digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    disclosure: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    proposal: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    response_digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    capture_digest: Mapped[str | None] = mapped_column(String(128), nullable=True)
    capture_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    provider_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    circuit_open: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    detail: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class DisclosureRecord(GatewayBase):
    __tablename__ = "gw_disclosure_records"
    __table_args__ = (
        UniqueConstraint("workspace_id", "purpose", "dto_digest", name="uq_gw_disclosure_digest"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(128), nullable=False)
    dto_digest: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    first_used_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_used_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class DisclosureUse(GatewayBase):
    __tablename__ = "gw_disclosure_uses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    record_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    workspace_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    purpose: Mapped[str] = mapped_column(String(128), nullable=False)
    dto_digest: Mapped[str] = mapped_column(String(128), nullable=False)
    used_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    run_id: Mapped[str | None] = mapped_column(String(128), nullable=True)


class DisclosureBudget(GatewayBase):
    __tablename__ = "gw_disclosure_budgets"

    workspace_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    purpose: Mapped[str] = mapped_column(String(128), primary_key=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class PolicyEvent(GatewayBase):
    __tablename__ = "gw_policy_events"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    run_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    workspace_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        MutableDict.as_mutable(JSON), nullable=False, default=dict
    )
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class AuditHead(GatewayBase):
    __tablename__ = "gw_audit_head"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AuditCheckpoint(GatewayBase):
    __tablename__ = "gw_audit_checkpoints"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    note: Mapped[str | None] = mapped_column(String(256), nullable=True)


class DecisionExistsError(Exception):
    """Raised when a concurrent insert loses the unique ``run_id`` race."""


# ---------------------------------------------------------------------------
# Engine / session helpers (gateway-only database)
# ---------------------------------------------------------------------------


def _sqlite_path(url: str) -> str | None:
    marker = ":///"
    if url.startswith("sqlite") and marker in url:
        return url.split(marker, 1)[1]
    return None


def create_gateway_engine_for_url(url: str, *, echo: bool = False) -> Engine:
    kwargs: dict[str, Any] = {"echo": echo, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        path = _sqlite_path(url)
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        if path == ":memory:" or ":memory:" in url or url in {"sqlite://", "sqlite+pysqlite://"}:
            kwargs["poolclass"] = StaticPool
        engine = create_engine(url, **kwargs)

        @event.listens_for(engine, "connect")
        def _set_gateway_sqlite_pragmas(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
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


def get_gateway_engine(settings: Settings | None = None) -> Engine:
    settings = settings or get_settings()
    url = settings.gateway_sqlalchemy_url
    with _engine_lock:
        engine = _engines.get(url)
        if engine is None:
            engine = create_gateway_engine_for_url(url)
            _engines[url] = engine
        return engine


def get_gateway_sessionmaker(settings: Settings | None = None) -> sessionmaker[Session]:
    settings = settings or get_settings()
    url = settings.gateway_sqlalchemy_url
    with _engine_lock:
        factory = _sessionmakers.get(url)
        if factory is None:
            engine = _engines.get(url)
            if engine is None:
                engine = create_gateway_engine_for_url(url)
                _engines[url] = engine
            factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
            _sessionmakers[url] = factory
        return factory


def reset_gateway_engines() -> None:
    """Dispose cached gateway engines (used when tests switch URLs)."""
    global _engines, _sessionmakers
    with _engine_lock:
        for engine in _engines.values():
            engine.dispose()
        _engines = {}
        _sessionmakers = {}


@contextmanager
def gateway_session_scope(settings: Settings | None = None) -> Iterator[Session]:
    factory = get_gateway_sessionmaker(settings)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def init_gateway_db(settings: Settings | None = None) -> Engine:
    """Create gateway tables and the audit head.  Idempotent."""
    settings = settings or get_settings()
    engine = get_gateway_engine(settings)
    GatewayBase.metadata.create_all(engine)
    with gateway_session_scope(settings) as session:
        if session.get(AuditHead, 1) is None:
            session.add(
                AuditHead(
                    id=1,
                    seq=0,
                    event_hash=GENESIS_HASH,
                    updated_at=utcnow(),
                )
            )
    return engine


def gateway_ready(settings: Settings | None = None) -> bool:
    """Readiness probe: database reachable and schema bootstrapped."""
    settings = settings or get_settings()
    try:
        engine = get_gateway_engine(settings)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            connection.execute(select(func.count()).select_from(ConsentRecord))
        return True
    except Exception:  # noqa: BLE001 - readiness must never raise
        return False


# Short aliases mirroring the rest of the project.
get_engine = get_gateway_engine
get_sessionmaker = get_gateway_sessionmaker
session_scope = gateway_session_scope
reset_engines = reset_gateway_engines


# ---------------------------------------------------------------------------
# Row conversion helpers
# ---------------------------------------------------------------------------


def _decision_to_dict(row: DecisionRecord) -> dict[str, Any]:
    return {
        "decision_id": row.id,
        "run_id": row.run_id,
        "workspace_id": row.workspace_id,
        "profile_key": row.profile_key,
        "purpose": row.purpose,
        "policy_id": row.policy_id,
        "policy_version": row.policy_version,
        "policy_digest": row.policy_digest,
        "mode": row.mode,
        "destination_id": row.destination_id,
        "provider": row.provider,
        "model_id": row.model_id,
        "intent": row.intent,
        "dto_digest": row.dto_digest,
        "snapshot_digest": row.snapshot_digest,
        "state": row.state,
        "reasons": list(row.reasons or []),
        "decision_at": iso_utc(row.decision_at),
        "requested_at": iso_utc(row.requested_at),
        "consent_jti": row.consent_jti,
        "request_digest": row.request_digest,
        "disclosure": dict(row.disclosure or {}),
        "proposal": row.proposal,
        "response_digest": row.response_digest,
        "capture_digest": row.capture_digest,
        "capture_expires_at": iso_utc(row.capture_expires_at),
        "provider_attempts": row.provider_attempts,
        "retries": row.retries,
        "circuit_open": row.circuit_open,
        "latency_ms": row.latency_ms,
        "detail": row.detail,
        "created_at": iso_utc(row.created_at),
        "updated_at": iso_utc(row.updated_at),
    }


def _decision_summary(row: DecisionRecord) -> dict[str, Any]:
    detail = row.detail if isinstance(row.detail, dict) else {}
    provider_audit = detail.get("provider_audit") if isinstance(detail, dict) else None
    summary: dict[str, Any] = {
        "decision_id": row.id,
        "run_id": row.run_id,
        "workspace_id": row.workspace_id,
        "state": row.state,
        "reasons": list(row.reasons or []),
        "intent": row.intent,
        "policy_id": row.policy_id,
        "policy_version": row.policy_version,
        "policy_digest": row.policy_digest,
        "destination_id": row.destination_id,
        "provider": row.provider,
        "model_id": row.model_id,
        "dto_digest": row.dto_digest,
        "decision_at": iso_utc(row.decision_at),
        "capture_digest": row.capture_digest,
        "capture_expires_at": iso_utc(row.capture_expires_at),
        "disclosure": dict(row.disclosure or {}),
    }
    if isinstance(provider_audit, dict):
        summary["provider_audit"] = provider_audit
        if isinstance(provider_audit.get("usage"), dict):
            summary["usage"] = provider_audit["usage"]
        if isinstance(provider_audit.get("cost"), dict):
            summary["cost"] = provider_audit["cost"]
        summary["actual_provider"] = provider_audit.get("actual_provider")
        summary["actual_model"] = provider_audit.get("actual_model")
    return summary


def _consent_to_dict(row: ConsentRecord) -> dict[str, Any]:
    return {
        "consent_id": row.id,
        "jti": row.jti,
        "workspace_id": row.workspace_id,
        "policy_id": row.policy_id,
        "policy_version": row.policy_version,
        "policy_digest": row.policy_digest,
        "mode": row.mode,
        "purpose": row.purpose,
        "destination_id": row.destination_id,
        "intent": row.intent,
        "dto_digest": row.dto_digest,
        "snapshot_digest": row.snapshot_digest,
        "expires_at": iso_utc(row.expires_at),
        "scope": row.scope,
        "status": row.status,
        "created_at": iso_utc(row.created_at),
        "updated_at": iso_utc(row.updated_at),
        "revoked_at": iso_utc(row.revoked_at),
    }


# ---------------------------------------------------------------------------
# Audit chain
# ---------------------------------------------------------------------------


def _event_content(row: PolicyEvent) -> dict[str, Any]:
    return {
        "seq": row.seq,
        "event_type": row.event_type,
        "event_id": row.event_id,
        "created_at": row.created_at,
        "prev_hash": row.prev_hash,
        "payload": row.payload,
    }


def _lock_audit_head(session: Session, now: datetime) -> AuditHead:
    head = session.scalar(select(AuditHead).where(AuditHead.id == 1).with_for_update())
    if head is None:
        head = AuditHead(id=1, seq=0, event_hash=GENESIS_HASH, updated_at=now)
        session.add(head)
        session.flush()
    return head


def _append_event_in_session(
    session: Session,
    *,
    event_type: str,
    payload: dict[str, Any],
    now: datetime,
    decision_id: str | None = None,
    run_id: str | None = None,
    workspace_id: str | None = None,
) -> PolicyEvent:
    head = _lock_audit_head(session, now)
    seq = int(head.seq or 0) + 1
    prev_hash = head.event_hash or GENESIS_HASH
    created_at = iso_utc(now)
    event_id = new_id()
    content = {
        "seq": seq,
        "event_type": event_type,
        "event_id": event_id,
        "created_at": created_at,
        "prev_hash": prev_hash,
        "payload": payload,
    }
    event_hash = sha256_json(content)
    row = PolicyEvent(
        seq=seq,
        event_id=event_id,
        event_type=event_type,
        decision_id=decision_id,
        run_id=run_id,
        workspace_id=workspace_id,
        created_at=created_at,
        payload=payload,
        prev_hash=prev_hash,
        event_hash=event_hash,
    )
    session.add(row)
    head.seq = seq
    head.event_hash = event_hash
    head.updated_at = now
    session.flush()
    return row


def append_policy_event(
    settings: Settings,
    *,
    event_type: str,
    payload: dict[str, Any],
    now: datetime | None = None,
    decision_id: str | None = None,
    run_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Append one hash-chained event (used for conflict decisions)."""
    timestamp = to_naive_utc(now or utcnow())
    with _write_lock, gateway_session_scope(settings) as session:
        row = _append_event_in_session(
            session,
            event_type=event_type,
            payload=payload,
            now=timestamp,
            decision_id=decision_id,
            run_id=run_id,
            workspace_id=workspace_id,
        )
        return {"seq": row.seq, "event_hash": row.event_hash}


def create_audit_checkpoint(
    settings: Settings,
    *,
    note: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Persist an optional checkpoint of the current audit head."""
    timestamp = to_naive_utc(now or utcnow())
    with _write_lock, gateway_session_scope(settings) as session:
        head = _lock_audit_head(session, timestamp)
        checkpoint = AuditCheckpoint(
            id=new_id(),
            seq=int(head.seq or 0),
            event_hash=head.event_hash,
            created_at=timestamp,
            note=note,
        )
        session.add(checkpoint)
        session.flush()
        return {
            "checkpoint_id": checkpoint.id,
            "seq": checkpoint.seq,
            "event_hash": checkpoint.event_hash,
            "created_at": iso_utc(checkpoint.created_at),
            "note": note,
        }


def verify_audit_chain(settings: Settings | None = None, *, now: datetime | None = None) -> dict[str, Any]:
    """Recompute the hash chain and compare it with the audit head."""
    settings = settings or get_settings()
    with gateway_session_scope(settings) as session:
        head = session.get(AuditHead, 1)
        rows = list(session.scalars(select(PolicyEvent).order_by(PolicyEvent.seq)).all())
    head_seq = int(head.seq) if head is not None else 0
    head_hash = head.event_hash if head is not None else GENESIS_HASH
    expected_prev = GENESIS_HASH
    expected_seq = 1
    first_broken: int | None = None
    reason: str | None = None
    for row in rows:
        if int(row.seq) != expected_seq:
            first_broken = expected_seq
            reason = "sequence_gap"
            break
        recomputed = sha256_json(_event_content(row))
        if row.prev_hash != expected_prev:
            first_broken = int(row.seq)
            reason = "prev_hash_mismatch"
            break
        if row.event_hash != recomputed:
            first_broken = int(row.seq)
            reason = "event_hash_mismatch"
            break
        expected_prev = recomputed
        expected_seq += 1
    if first_broken is None:
        if head_seq > len(rows):
            first_broken = len(rows) + 1
            reason = "missing_event"
        elif head_seq < len(rows):
            first_broken = head_seq + 1
            reason = "event_beyond_head"
        elif head_hash != expected_prev:
            first_broken = len(rows) or 1
            reason = "head_hash_mismatch"
    valid = first_broken is None
    return {
        "valid": valid,
        "events": len(rows),
        "checked": len(rows),
        "first_broken_seq": first_broken,
        "reason": reason,
        "head": {"seq": head_seq, "event_hash": head_hash},
        "genesis_hash": GENESIS_HASH,
        "verified_at": iso_utc(now or utcnow()),
    }


# ---------------------------------------------------------------------------
# Consents
# ---------------------------------------------------------------------------


def register_consent(settings: Settings, data: dict[str, Any], *, now: datetime) -> dict[str, Any]:
    """Upsert a gateway consent record keyed by ``jti``.

    A revoked record is never silently reactivated by a repeated registration;
    other records are updated in place while keeping their stable consent id.
    """
    timestamp = to_naive_utc(now)
    with _write_lock, gateway_session_scope(settings) as session:
        existing = session.scalar(select(ConsentRecord).where(ConsentRecord.jti == data["jti"]))
        if existing is None:
            row = ConsentRecord(
                id=new_id(),
                jti=data["jti"],
                workspace_id=data["workspace_id"],
                policy_id=data["policy_id"],
                policy_version=data["policy_version"],
                policy_digest=data["policy_digest"],
                mode=data["mode"],
                purpose=data["purpose"],
                destination_id=data["destination_id"],
                intent=data["intent"],
                dto_digest=data["dto_digest"],
                snapshot_digest=data["snapshot_digest"],
                expires_at=to_naive_utc(data["expires_at"]),
                scope=data.get("scope"),
                status="active",
                created_at=timestamp,
                updated_at=timestamp,
                revoked_at=None,
            )
            session.add(row)
            session.flush()
        else:
            row = existing
            if row.status != "revoked":
                row.workspace_id = data["workspace_id"]
                row.policy_id = data["policy_id"]
                row.policy_version = data["policy_version"]
                row.policy_digest = data["policy_digest"]
                row.mode = data["mode"]
                row.purpose = data["purpose"]
                row.destination_id = data["destination_id"]
                row.intent = data["intent"]
                row.dto_digest = data["dto_digest"]
                row.snapshot_digest = data["snapshot_digest"]
                row.expires_at = to_naive_utc(data["expires_at"])
                row.scope = data.get("scope")
                row.updated_at = timestamp
        payload = _consent_to_dict(row)
        _append_event_in_session(
            session,
            event_type="consent_registered",
            payload=payload,
            now=timestamp,
            workspace_id=row.workspace_id,
        )
        return payload


def revoke_consent(settings: Settings, jti: str, *, now: datetime) -> dict[str, Any] | None:
    timestamp = to_naive_utc(now)
    with _write_lock, gateway_session_scope(settings) as session:
        row = session.scalar(select(ConsentRecord).where(ConsentRecord.jti == jti))
        if row is None:
            return None
        if row.status != "revoked":
            row.status = "revoked"
            row.revoked_at = timestamp
            row.updated_at = timestamp
            payload = _consent_to_dict(row)
            _append_event_in_session(
                session,
                event_type="consent_revoked",
                payload=payload,
                now=timestamp,
                workspace_id=row.workspace_id,
            )
        return _consent_to_dict(row)


def get_consent(settings: Settings, jti: str) -> dict[str, Any] | None:
    with gateway_session_scope(settings) as session:
        row = session.scalar(select(ConsentRecord).where(ConsentRecord.jti == jti))
        return _consent_to_dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Decisions
# ---------------------------------------------------------------------------


def insert_decision(
    settings: Settings,
    decision: dict[str, Any],
    *,
    event_payload: dict[str, Any],
    event_type: str = "decision",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Persist a decision and its hash-chained audit event atomically."""
    timestamp = to_naive_utc(now or decision.get("decision_at") or utcnow())
    try:
        with _write_lock, gateway_session_scope(settings) as session:
            row = DecisionRecord(
                id=decision["decision_id"],
                run_id=decision["run_id"],
                workspace_id=decision["workspace_id"],
                profile_key=decision.get("profile_key"),
                purpose=decision["purpose"],
                policy_id=decision["policy_id"],
                policy_version=decision["policy_version"],
                policy_digest=decision["policy_digest"],
                mode=decision.get("mode"),
                destination_id=decision["destination_id"],
                provider=decision.get("provider"),
                model_id=decision.get("model_id"),
                intent=decision.get("intent"),
                dto_digest=decision["dto_digest"],
                snapshot_digest=decision["snapshot_digest"],
                state=decision["state"],
                reasons=list(decision.get("reasons") or []),
                decision_at=to_naive_utc(decision["decision_at"]),
                requested_at=(
                    to_naive_utc(decision["requested_at"]) if decision.get("requested_at") else None
                ),
                consent_jti=decision.get("consent_jti"),
                request_digest=decision.get("request_digest"),
                disclosure=decision.get("disclosure") or {},
                proposal=decision.get("proposal"),
                response_digest=decision.get("response_digest"),
                capture_digest=decision.get("capture_digest"),
                capture_expires_at=(
                    to_naive_utc(decision["capture_expires_at"])
                    if decision.get("capture_expires_at")
                    else None
                ),
                provider_attempts=int(decision.get("provider_attempts") or 0),
                retries=int(decision.get("retries") or 0),
                circuit_open=bool(decision.get("circuit_open")),
                latency_ms=int(decision.get("latency_ms") or 0),
                detail=decision.get("detail"),
                created_at=to_naive_utc(decision.get("created_at") or timestamp),
                updated_at=to_naive_utc(decision.get("updated_at") or timestamp),
            )
            session.add(row)
            _append_event_in_session(
                session,
                event_type=event_type,
                payload=event_payload,
                now=timestamp,
                decision_id=row.id,
                run_id=row.run_id,
                workspace_id=row.workspace_id,
            )
            session.flush()
            return _decision_to_dict(row)
    except IntegrityError as exc:
        raise DecisionExistsError(decision["run_id"]) from exc


def get_decision(settings: Settings, run_id: str) -> dict[str, Any] | None:
    with gateway_session_scope(settings) as session:
        row = session.scalar(select(DecisionRecord).where(DecisionRecord.run_id == run_id))
        return _decision_to_dict(row) if row is not None else None


def list_decisions(
    settings: Settings,
    *,
    limit: int = 50,
    workspace_id: str | None = None,
) -> list[dict[str, Any]]:
    with gateway_session_scope(settings) as session:
        query = select(DecisionRecord).order_by(
            DecisionRecord.decision_at.desc(), DecisionRecord.created_at.desc()
        )
        if workspace_id:
            query = query.where(DecisionRecord.workspace_id == workspace_id)
        rows = list(session.scalars(query.limit(max(1, min(int(limit), 200)))).all())
        return [_decision_summary(row) for row in rows]


# ---------------------------------------------------------------------------
# Disclosure risk history
# ---------------------------------------------------------------------------


def disclosure_risk_history(
    settings: Settings,
    *,
    workspace_id: str,
    since: datetime,
    profile_key: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    """Return approved disclosure risk records inside the rolling window.

    The risk record is the compact local metadata persisted in
    ``gw_decisions.detail["risk"]``: disclosed field names and derived
    anchor intervals, never raw ledger data.  Denied requests do not consume
    budget and are excluded from the attacker's accumulated view.
    """
    cutoff = to_naive_utc(since)
    with gateway_session_scope(settings) as session:
        query = (
            select(DecisionRecord)
            .where(
                DecisionRecord.workspace_id == workspace_id,
                DecisionRecord.state != "DENIED",
                DecisionRecord.decision_at > cutoff,
            )
            .order_by(DecisionRecord.decision_at.desc())
        )
        if profile_key is not None:
            query = query.where(DecisionRecord.profile_key == profile_key)
        rows = list(session.scalars(query.limit(max(1, int(limit)))).all())
    history: list[dict[str, Any]] = []
    for row in rows:
        detail = row.detail if isinstance(row.detail, dict) else {}
        risk = detail.get("risk") if isinstance(detail, dict) else None
        if not isinstance(risk, dict) or not isinstance(risk.get("fields"), list):
            continue
        history.append(
            {
                "run_id": row.run_id,
                "decision_at": iso_utc(row.decision_at),
                "state": row.state,
                "dto_digest": row.dto_digest,
                "profile_key": row.profile_key,
                "fields": list(risk.get("fields") or []),
                "derived_intervals": dict(risk.get("derived_intervals") or {}),
            }
        )
    return history


# ---------------------------------------------------------------------------
# Disclosure budget
# ---------------------------------------------------------------------------


def _count_window(
    session: Session,
    *,
    workspace_id: str,
    purpose: str,
    cutoff: datetime,
) -> tuple[int, int]:
    base = [
        DisclosureUse.workspace_id == workspace_id,
        DisclosureUse.purpose == purpose,
        DisclosureUse.used_at > cutoff,
    ]
    requests = session.scalar(select(func.count()).select_from(DisclosureUse).where(*base)) or 0
    distinct = (
        session.scalar(
            select(func.count(func.distinct(DisclosureUse.dto_digest))).where(*base)
        )
        or 0
    )
    return int(requests), int(distinct)


def disclosure_snapshot(
    settings: Settings,
    *,
    workspace_id: str,
    purpose: str,
    now: datetime,
    max_distinct: int,
    window_hours: int,
    dto_digest: str | None = None,
) -> dict[str, Any]:
    """Read-only budget view used when no reservation is made."""
    cutoff = to_naive_utc(now) - timedelta(hours=int(window_hours))
    with gateway_session_scope(settings) as session:
        request_count, distinct_count = _count_window(
            session, workspace_id=workspace_id, purpose=purpose, cutoff=cutoff
        )
        record_id: str | None = None
        reused = False
        if dto_digest:
            existing_use = session.scalar(
                select(DisclosureUse)
                .where(
                    DisclosureUse.workspace_id == workspace_id,
                    DisclosureUse.purpose == purpose,
                    DisclosureUse.dto_digest == dto_digest,
                    DisclosureUse.used_at > cutoff,
                )
                .limit(1)
            )
            if existing_use is not None:
                reused = True
                record_id = existing_use.record_id
    return {
        "record_id": record_id,
        "reused": reused,
        "distinct_used": distinct_count,
        "limit": int(max_distinct),
        "window_hours": int(window_hours),
        "request_count": request_count,
    }


def reserve_disclosure(
    settings: Settings,
    *,
    workspace_id: str,
    purpose: str,
    dto_digest: str,
    run_id: str | None,
    now: datetime,
    max_distinct: int,
    window_hours: int,
    max_requests: int,
) -> dict[str, Any]:
    """Atomically reserve one request and (if new) one distinct DTO disclosure.

    Returns ``allowed`` plus a disclosure summary.  Denials reserve nothing.
    The row lock on ``gw_disclosure_budgets`` plus the in-process write lock
    serialise concurrent reservations on SQLite and PostgreSQL.
    """
    timestamp = to_naive_utc(now)
    cutoff = timestamp - timedelta(hours=int(window_hours))
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            with _write_lock, gateway_session_scope(settings) as session:
                budget = session.scalar(
                    select(DisclosureBudget)
                    .where(
                        DisclosureBudget.workspace_id == workspace_id,
                        DisclosureBudget.purpose == purpose,
                    )
                    .with_for_update()
                )
                if budget is None:
                    session.add(
                        DisclosureBudget(
                            workspace_id=workspace_id,
                            purpose=purpose,
                            updated_at=timestamp,
                        )
                    )
                    session.flush()
                else:
                    budget.updated_at = timestamp
                request_count, distinct_count = _count_window(
                    session, workspace_id=workspace_id, purpose=purpose, cutoff=cutoff
                )
                existing_use = session.scalar(
                    select(DisclosureUse)
                    .where(
                        DisclosureUse.workspace_id == workspace_id,
                        DisclosureUse.purpose == purpose,
                        DisclosureUse.dto_digest == dto_digest,
                        DisclosureUse.used_at > cutoff,
                    )
                    .limit(1)
                )
                existing_record = session.scalar(
                    select(DisclosureRecord).where(
                        DisclosureRecord.workspace_id == workspace_id,
                        DisclosureRecord.purpose == purpose,
                        DisclosureRecord.dto_digest == dto_digest,
                    )
                )
                reused = existing_use is not None
                summary = {
                    "record_id": existing_record.id if existing_record is not None else None,
                    "reused": reused,
                    "distinct_used": distinct_count,
                    "limit": int(max_distinct),
                    "window_hours": int(window_hours),
                    "request_count": request_count,
                }
                if not reused and distinct_count >= int(max_distinct):
                    summary["allowed"] = False
                    summary["reason"] = "DISCLOSURE_BUDGET_EXCEEDED"
                    return summary
                if request_count >= int(max_requests):
                    summary["allowed"] = False
                    summary["reason"] = "REQUEST_BUDGET_EXCEEDED"
                    return summary
                if existing_record is None:
                    existing_record = DisclosureRecord(
                        id=new_id(),
                        workspace_id=workspace_id,
                        purpose=purpose,
                        dto_digest=dto_digest,
                        first_used_at=timestamp,
                        last_used_at=timestamp,
                        request_count=0,
                    )
                    session.add(existing_record)
                    session.flush()
                existing_record.last_used_at = timestamp
                existing_record.request_count = int(existing_record.request_count or 0) + 1
                session.add(
                    DisclosureUse(
                        record_id=existing_record.id,
                        workspace_id=workspace_id,
                        purpose=purpose,
                        dto_digest=dto_digest,
                        used_at=timestamp,
                        run_id=run_id,
                    )
                )
                session.flush()
                summary.update(
                    {
                        "allowed": True,
                        "reason": None,
                        "record_id": existing_record.id,
                        "reused": reused,
                        "distinct_used": distinct_count + (0 if reused else 1),
                        "request_count": request_count + 1,
                    }
                )
                return summary
        except IntegrityError as exc:  # concurrent first reservation for a budget row
            last_error = exc
            continue
    raise RuntimeError("Could not reserve disclosure budget") from last_error
