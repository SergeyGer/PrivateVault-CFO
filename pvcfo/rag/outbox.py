"""Outbox worker for RAG indexing.

The ledger/ingestion transaction writes ``OutboxEvent`` rows; this module
processes them outside the ledger transaction.  Processing never mutates
ledger rows.  A missing Qdrant (or embedding provider) is recorded as a failed
attempt and retried later with backoff; events remain ``pending`` until
``outbox_max_attempts`` is reached.  Documents move from ``INDEX_PENDING`` to
``INDEXED`` only after every index event belonging to them is done.
"""

from __future__ import annotations

import contextlib
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.core.timeutil import utcnow
from pvcfo.db.models import Document, ImportJob, OutboxEvent, Transaction
from pvcfo.rag.errors import RagUnavailableError
from pvcfo.rag.index import RagIndex

# No extra settings exist for outbox backoff; these conservative local defaults
# keep retries exponential and bounded.  Attempts are incremented when an
# event is claimed.
OUTBOX_BACKOFF_BASE_SECONDS = 5.0
OUTBOX_BACKOFF_MAX_SECONDS = 300.0
DEFAULT_OUTBOX_LIMIT = 50
# Persisted timestamps are truncated to whole seconds; claiming events that
# became available within the current second avoids a spurious one-second lag
# (and tolerates callers that set available_at with sub-second precision).
_CLAIM_TOLERANCE = timedelta(seconds=1)


class _UnsupportedOutboxEvent(Exception):
    pass


def _safe_error(exc: BaseException) -> str:
    message = getattr(exc, "message", None) or str(exc) or type(exc).__name__
    text = f"{type(exc).__name__}: {message}"
    return text[:500]


def _backoff_seconds(attempts: int) -> float:
    exponent = max(int(attempts) - 1, 0)
    return min(OUTBOX_BACKOFF_BASE_SECONDS * (2**exponent), OUTBOX_BACKOFF_MAX_SECONDS)


def _claim_events(session: Session, *, limit: int, now: Any) -> list[str]:
    candidates = list(
        session.execute(
            select(OutboxEvent)
            .where(
                OutboxEvent.status == "pending",
                OutboxEvent.available_at <= now + _CLAIM_TOLERANCE,
            )
            .order_by(OutboxEvent.available_at, OutboxEvent.created_at, OutboxEvent.id)
            .limit(limit)
        ).scalars()
    )
    claimed_ids: list[str] = []
    for event in candidates:
        result = session.execute(
            update(OutboxEvent)
            .where(OutboxEvent.id == event.id, OutboxEvent.status == "pending")
            .values(status="processing", attempts=OutboxEvent.attempts + 1)
            .execution_options(synchronize_session=False)
        )
        if getattr(result, "rowcount", 0) == 1:
            claimed_ids.append(event.id)
    if claimed_ids:
        session.commit()
        # With expire_on_commit=False the ORM identity map still holds the
        # pre-claim status/attempts; force reloads for the processing loop.
        session.expire_all()
    return claimed_ids


def _process_event(
    session: Session, event: OutboxEvent, index: RagIndex
) -> tuple[dict[str, Any], str | None]:
    """Apply one event; returns (result_summary, affected_document_id)."""

    if event.event_type == "index.transaction":
        transaction = session.get(Transaction, event.entity_id)
        if transaction is None or transaction.workspace_id != event.workspace_id:
            deleted = index.delete_entity(event.workspace_id, "transaction", event.entity_id)
            return (
                {"action": "deleted", "reason": "transaction_missing", "deleted": deleted},
                None,
            )
        if getattr(transaction, "status", "committed") != "committed":
            deleted = index.delete_entity(event.workspace_id, "transaction", transaction.id)
            return (
                {"action": "deleted", "reason": "transaction_not_committed", "deleted": deleted},
                transaction.document_id,
            )
        result = index.upsert_transaction(transaction, session=session)
        return result, transaction.document_id

    if event.event_type == "index.document":
        document = session.get(Document, event.entity_id)
        if document is None or document.workspace_id != event.workspace_id:
            deleted = index.delete_entity(event.workspace_id, "document", event.entity_id)
            return (
                {"action": "deleted", "reason": "document_missing", "deleted": deleted},
                None,
            )
        result = index.index_document(session, document.id, workspace_id=event.workspace_id)
        return result, document.id

    raise _UnsupportedOutboxEvent(f"Unsupported outbox event_type: {event.event_type}")


def _document_has_unfinished_events(session: Session, document: Document) -> bool:
    transaction_ids = list(
        session.execute(
            select(Transaction.id).where(
                Transaction.workspace_id == document.workspace_id,
                Transaction.document_id == document.id,
            )
        ).scalars()
    )
    conditions = [
        and_(
            OutboxEvent.event_type == "index.document",
            OutboxEvent.entity_id == document.id,
        )
    ]
    if transaction_ids:
        conditions.append(
            and_(
                OutboxEvent.event_type == "index.transaction",
                OutboxEvent.entity_id.in_(transaction_ids),
            )
        )
    unresolved = session.execute(
        select(func.count())
        .select_from(OutboxEvent)
        .where(
            OutboxEvent.workspace_id == document.workspace_id,
            OutboxEvent.status != "done",
            or_(*conditions),
        )
    ).scalar_one()
    return int(unresolved) > 0


def _mark_documents_indexed(
    session: Session, document_ids: set[str], *, now: Any
) -> list[str]:
    indexed: list[str] = []
    for document_id in sorted(document_ids):
        document = session.get(Document, document_id)
        if document is None:
            continue
        if _document_has_unfinished_events(session, document):
            continue
        changed = False
        if document.status == "INDEX_PENDING":
            document.status = "INDEXED"
            changed = True
        jobs = session.execute(
            select(ImportJob).where(ImportJob.document_id == document.id)
        ).scalars()
        for job in jobs:
            if job.status == "INDEX_PENDING":
                job.status = "INDEXED"
                changed = True
        if changed:
            indexed.append(document.id)
    if indexed:
        session.commit()
    return indexed


def _process_outbox_session(
    session: Session,
    *,
    settings: Settings | None = None,
    limit: int = DEFAULT_OUTBOX_LIMIT,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    """Process up to ``limit`` pending/available index outbox events.

    Returns a summary with ``claimed``, ``done``, ``failed`` (terminal after
    max attempts), ``retried`` (left pending with backoff), per-event status and
    ``documents_indexed``.  No ledger row is modified.  Qdrant/embedding
    unavailability is handled as a retryable failure, never as an exception to
    the worker loop.
    """

    settings = settings or get_settings()
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError):
        limit = DEFAULT_OUTBOX_LIMIT
    summary: dict[str, Any] = {
        "claimed": 0,
        "done": 0,
        "failed": 0,
        "retried": 0,
        "processed": 0,
        "events": [],
        "documents_indexed": [],
        "qdrant_available": True,
    }
    if limit <= 0:
        return summary

    now = utcnow()
    claimed_ids = _claim_events(session, limit=limit, now=now)
    summary["claimed"] = len(claimed_ids)
    if not claimed_ids:
        return summary

    max_attempts = max(1, int(getattr(settings, "outbox_max_attempts", 8) or 8))
    rag_index = index
    owned_index = False
    unavailable_error: BaseException | None = None
    affected_documents: set[str] = set()

    try:
        for event_id in claimed_ids:
            event = session.get(OutboxEvent, event_id, populate_existing=True)
            if event is None:  # pragma: no cover - deleted concurrently
                continue
            status = "failed"
            error_text: str | None = None
            try:
                if unavailable_error is not None:
                    # Fail fast: do not wait for a timeout per claimed event when
                    # the local Qdrant/embedding service is down.
                    raise unavailable_error
                if rag_index is None:
                    rag_index = RagIndex(settings=settings)
                    owned_index = index is None
                result, affected_document = _process_event(session, event, rag_index)
                if affected_document:
                    affected_documents.add(affected_document)
                event.status = "done"
                event.last_error = None
                event.processed_at = now
                summary["done"] += 1
                summary["processed"] += 1
                status = "done"
                summary["events"].append(
                    {
                        "id": event.id,
                        "event_type": event.event_type,
                        "status": status,
                        "attempts": event.attempts,
                        "result_action": result.get("action") if isinstance(result, dict) else None,
                    }
                )
            except _UnsupportedOutboxEvent as exc:
                # Non-retryable programming/data error.
                event.status = "failed"
                event.last_error = _safe_error(exc)
                event.processed_at = now
                summary["failed"] += 1
                summary["events"].append(
                    {
                        "id": event.id,
                        "event_type": event.event_type,
                        "status": "failed",
                        "attempts": event.attempts,
                        "error": event.last_error,
                    }
                )
                session.commit()
                continue
            except Exception as exc:  # noqa: BLE001 - worker must never leak into ledger
                if isinstance(exc, RagUnavailableError):
                    unavailable_error = exc
                    summary["qdrant_available"] = False
                error_text = _safe_error(exc)
                attempts = int(event.attempts or 1)
                event.last_error = error_text
                if attempts >= max_attempts:
                    event.status = "failed"
                    event.processed_at = now
                    summary["failed"] += 1
                    status = "failed"
                else:
                    event.status = "pending"
                    event.processed_at = None
                    event.available_at = now + timedelta(seconds=_backoff_seconds(attempts))
                    summary["retried"] += 1
                    status = "pending"
                summary["events"].append(
                    {
                        "id": event.id,
                        "event_type": event.event_type,
                        "status": status,
                        "attempts": event.attempts,
                        "error": error_text,
                    }
                )
            session.commit()

        summary["documents_indexed"] = _mark_documents_indexed(
            session, affected_documents, now=now
        )
    finally:
        if owned_index and rag_index is not None and hasattr(rag_index, "close"):
            with contextlib.suppress(Exception):  # pragma: no cover - best effort
                rag_index.close()
    return summary


def process_outbox(
    session: Session | Settings | None = None,
    *,
    settings: Settings | None = None,
    limit: int = DEFAULT_OUTBOX_LIMIT,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    """Process pending outbox events.

    The API worker calls this as ``process_outbox(settings)`` (a settings
    object, opening its own DB session), while tests/workers that already own a
    session call ``process_outbox(session, settings=...)``.  Both forms are
    accepted.  See :func:`_process_outbox_session` for the processing rules.
    """

    if isinstance(session, Settings):
        settings = session
        session = None
    if session is None:
        settings = settings or get_settings()
        # Imported lazily so importing pvcfo.rag does not pull in engine setup.
        from pvcfo.db.session import session_scope

        with session_scope(settings) as db:
            return _process_outbox_session(db, settings=settings, limit=limit, index=index)
    if not (hasattr(session, "execute") and hasattr(session, "get") and hasattr(session, "commit")):
        raise TypeError("process_outbox expects a SQLAlchemy Session or Settings")
    return _process_outbox_session(session, settings=settings, limit=limit, index=index)


def process_pending_outbox(
    session: Session | Settings | None = None,
    *,
    settings: Settings | None = None,
    limit: int = DEFAULT_OUTBOX_LIMIT,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    """Alias used by the API/worker for :func:`process_outbox`.

    Accepts ``process_pending_outbox(settings)`` (worker style) or
    ``process_pending_outbox(session, settings=...)``.
    """

    return process_outbox(session, settings=settings, limit=limit, index=index)


def process_pending_events(
    session: Session | Settings | None = None,
    *,
    settings: Settings | None = None,
    limit: int = DEFAULT_OUTBOX_LIMIT,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    """Alias for :func:`process_outbox` (worker naming)."""

    return process_outbox(session, settings=settings, limit=limit, index=index)


def rebuild_index_for_workspace(
    session: Session,
    workspace_id: str,
    *,
    settings: Settings | None = None,
    index: RagIndex | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Rebuild and verify one workspace's index from authoritative rows.

    The underlying rebuild raises typed RAG errors (for example
    ``RagUnavailableError`` when Qdrant is down); callers decide whether to
    surface or retry.  Ledger rows are only read.
    """

    if index is None:
        index = RagIndex(settings=settings or get_settings())
    return index.rebuild_index(session, workspace_id, **kwargs)


__all__ = [
    "process_outbox",
    "process_pending_outbox",
    "process_pending_events",
    "rebuild_index_for_workspace",
    "OUTBOX_BACKOFF_BASE_SECONDS",
    "OUTBOX_BACKOFF_MAX_SECONDS",
]
