"""Unit tests for outbox processing with a temporary SQLite database.

Rows are created directly through the ORM; no ledger service is involved.
Qdrant is replaced by an in-memory fake (or a failing fake for retry tests).
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from pvcfo.config import get_settings
from pvcfo.core.timeutil import utcnow
from pvcfo.db.base import Base
from pvcfo.db.models import (
    Account,
    Document,
    DocumentChunk,
    ImportJob,
    OutboxEvent,
    Transaction,
    Workspace,
)
from pvcfo.rag import outbox as outbox_module
from pvcfo.rag.errors import RagUnavailableError
from pvcfo.rag.outbox import (
    OUTBOX_BACKOFF_BASE_SECONDS,
    process_outbox,
    process_pending_events,
    process_pending_outbox,
)


class FakeIndex:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.closed = False

    def upsert_transaction(self, transaction, session=None):
        self.calls.append(("transaction", transaction.id))
        return {"action": "upserted"}

    def index_document(self, session, document_id, workspace_id=None):
        self.calls.append(("document", document_id))
        return {"action": "upserted", "chunks": 1}

    def delete_entity(self, workspace_id, kind, entity_id, **kwargs):
        self.calls.append(("delete", workspace_id, kind, entity_id))
        return 0

    def close(self):
        self.closed = True


class BrokenIndex:
    def __init__(self, *args, **kwargs):
        pass

    def upsert_transaction(self, transaction, session=None):
        raise RagUnavailableError("Local Qdrant service is unavailable")

    def index_document(self, session, document_id, workspace_id=None):
        raise RagUnavailableError("Local Qdrant service is unavailable")

    def delete_entity(self, workspace_id, kind, entity_id, **kwargs):
        raise RagUnavailableError("Local Qdrant service is unavailable")


@pytest.fixture()
def settings():
    return get_settings().model_copy(
        update={
            "embedding_provider": "hashing",
            "embedding_dim": 384,
            "masking_salt": "outbox-test-salt",
            "local_llm_provider": "none",
            "outbox_max_attempts": 3,
        }
    )


@pytest.fixture()
def session(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'rag-outbox.db'}",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = factory()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _seed(
    session,
    *,
    doc_status: str = "INDEX_PENDING",
    with_tx_event: bool = True,
    with_doc_event: bool = True,
    doc_event_available_at=None,
    commit_transaction: bool = True,
    with_job: bool = False,
    chunks: tuple[str, ...] = ("Rheinmarkt Monatsauszug Seite 1", "Mietzahlung Wohnbau AG"),
):
    workspace_id = f"ws-{uuid.uuid4().hex[:8]}"
    transaction_id = str(uuid.uuid4())
    document_id = str(uuid.uuid4())
    account_id = str(uuid.uuid4())
    session.add(
        Workspace(
            id=workspace_id,
            name="Test Workspace",
            base_currency="EUR",
            risk_profile="conservative",
        )
    )
    session.flush()
    session.add(
        Account(
            id=account_id,
            workspace_id=workspace_id,
            name="Checking",
            kind="asset",
            subtype="checking",
            currency="EUR",
        )
    )
    session.flush()
    session.add(
        Document(
            id=document_id,
            workspace_id=workspace_id,
            kind="statement",
            filename="statement.pdf",
            mime_type="application/pdf",
            size_bytes=123,
            sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            storage_path="/tmp/statement.pdf",
            status=doc_status,
            revision=1,
        )
    )
    session.flush()
    for index, text in enumerate(chunks):
        session.add(
            DocumentChunk(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                document_id=document_id,
                chunk_index=index,
                page=index + 1,
                text_masked=text,
                content_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            )
        )
    transaction = Transaction(
        id=transaction_id,
        workspace_id=workspace_id,
        account_id=account_id,
        document_id=document_id,
        booking_date=date(2026, 1, 5),
        amount_minor=-24580,
        currency="EUR",
        category="groceries",
        counterparty_name="Rheinmarkt",
        description="Lastschrift IBAN DE89 3704 0044 0532 0130 00 max@example.com",
        status="committed" if commit_transaction else "pending",
        fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        external_tx_id="EXT-1",
        revision=1,
    )
    session.add(transaction)
    if with_job:
        session.add(
            ImportJob(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                document_id=document_id,
                kind="statement",
                status="INDEX_PENDING",
                auto_commit=True,
                correlation_id=str(uuid.uuid4()),
            )
        )
    session.flush()
    events = []
    if with_tx_event:
        event = OutboxEvent(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            event_type="index.transaction",
            entity_id=transaction_id,
            revision=1,
            available_at=utcnow() - timedelta(seconds=1),
        )
        session.add(event)
        events.append(event)
    if with_doc_event:
        event = OutboxEvent(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            event_type="index.document",
            entity_id=document_id,
            revision=1,
            available_at=doc_event_available_at or (utcnow() - timedelta(seconds=1)),
        )
        session.add(event)
        events.append(event)
    session.commit()
    return SimpleNamespace(
        workspace_id=workspace_id,
        transaction_id=transaction_id,
        document_id=document_id,
        account_id=account_id,
        events=events,
        transaction=transaction,
        document=session.get(Document, document_id),
    )


def test_process_outbox_indexes_events_marks_document_indexed_and_preserves_ledger(
    session, settings
):
    graph = _seed(session, with_job=True)
    before = {
        "counterparty": graph.transaction.counterparty_name,
        "description": graph.transaction.description,
        "amount_minor": graph.transaction.amount_minor,
        "category": graph.transaction.category,
        "status": graph.transaction.status,
        "revision": graph.transaction.revision,
    }
    fake = FakeIndex()
    summary = process_outbox(session, settings=settings, index=fake)
    assert summary["claimed"] == 2
    assert summary["done"] == 2
    assert summary["failed"] == 0
    assert summary["retried"] == 0
    assert summary["qdrant_available"] is True
    assert {call[0] for call in fake.calls} == {"transaction", "document"}
    for event in graph.events:
        session.refresh(event)
        assert event.status == "done"
        assert event.attempts == 1
        assert event.processed_at is not None
        assert event.last_error is None
    document = session.get(Document, graph.document_id)
    assert document.status == "INDEXED"
    job = session.query(ImportJob).filter_by(document_id=graph.document_id).one()
    assert job.status == "INDEXED"
    # No ledger mutation.
    transaction = session.get(Transaction, graph.transaction_id)
    assert transaction.counterparty_name == before["counterparty"]
    assert transaction.description == before["description"]
    assert transaction.amount_minor == before["amount_minor"]
    assert transaction.category == before["category"]
    assert transaction.status == before["status"]
    assert transaction.revision == before["revision"]


def test_document_stays_index_pending_while_a_document_event_is_pending(session, settings):
    future = utcnow() + timedelta(hours=1)
    graph = _seed(session, doc_event_available_at=future)
    tx_event = next(e for e in graph.events if e.event_type == "index.transaction")
    doc_event = next(e for e in graph.events if e.event_type == "index.document")
    fake = FakeIndex()
    first = process_outbox(session, settings=settings, index=fake)
    assert first["claimed"] == 1
    assert first["done"] == 1
    session.refresh(tx_event)
    session.refresh(doc_event)
    assert tx_event.status == "done"
    assert doc_event.status == "pending"
    assert session.get(Document, graph.document_id).status == "INDEX_PENDING"
    # Make the document event available and process it.
    doc_event.available_at = utcnow() - timedelta(seconds=1)
    session.commit()
    second = process_outbox(session, settings=settings, index=fake)
    assert second["claimed"] == 1
    assert second["done"] == 1
    session.refresh(doc_event)
    assert doc_event.status == "done"
    assert session.get(Document, graph.document_id).status == "INDEXED"


def test_missing_qdrant_retries_with_backoff_then_recovers(session, settings, monkeypatch):
    graph = _seed(session)
    tx_event = next(e for e in graph.events if e.event_type == "index.transaction")
    monkeypatch.setattr(outbox_module, "RagIndex", lambda settings=None: BrokenIndex())
    before = utcnow()
    summary = process_outbox(session, settings=settings)
    assert summary["claimed"] == 2
    assert summary["done"] == 0
    assert summary["failed"] == 0
    assert summary["retried"] == 2
    assert summary["qdrant_available"] is False
    for event in graph.events:
        session.refresh(event)
        assert event.status == "pending"
        assert event.attempts == 1
        assert event.processed_at is None
        assert event.last_error
        assert "unavailable" in event.last_error.lower()
        assert event.available_at > before
        # First failure uses the base backoff.
        assert event.available_at >= before + timedelta(seconds=OUTBOX_BACKOFF_BASE_SECONDS)
    assert session.get(Document, graph.document_id).status == "INDEX_PENDING"
    # Re-running immediately does not claim events scheduled in the future.
    again = process_outbox(session, settings=settings)
    assert again["claimed"] == 0
    # Make events available and restore a working index.
    for event in graph.events:
        event.available_at = utcnow() - timedelta(seconds=1)
    session.commit()
    monkeypatch.setattr(outbox_module, "RagIndex", lambda settings=None: FakeIndex())
    recovered = process_outbox(session, settings=settings)
    assert recovered["claimed"] == 2
    assert recovered["done"] == 2
    assert recovered["retried"] == 0
    session.refresh(tx_event)
    assert tx_event.attempts == 2
    assert session.get(Document, graph.document_id).status == "INDEXED"


def test_outbox_marks_failed_after_max_attempts_and_keeps_document_pending(
    session, settings, monkeypatch
):
    graph = _seed(session, with_doc_event=False)
    event = graph.events[0]
    event.attempts = settings.outbox_max_attempts - 1
    session.commit()
    monkeypatch.setattr(outbox_module, "RagIndex", lambda settings=None: BrokenIndex())
    summary = process_outbox(session, settings=settings)
    assert summary["claimed"] == 1
    assert summary["failed"] == 1
    assert summary["retried"] == 0
    session.refresh(event)
    assert event.status == "failed"
    assert event.attempts == settings.outbox_max_attempts
    assert event.processed_at is not None
    assert event.last_error
    assert session.get(Document, graph.document_id).status == "INDEX_PENDING"
    # Terminal failures are not claimed again.
    assert process_outbox(session, settings=settings)["claimed"] == 0


def test_unsupported_event_marks_failed_without_calling_index(session, settings):
    workspace_id = f"ws-{uuid.uuid4().hex[:8]}"
    session.add(Workspace(id=workspace_id, name="W", base_currency="EUR"))
    event = OutboxEvent(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        event_type="index.unknown",
        entity_id=str(uuid.uuid4()),
        revision=1,
        available_at=utcnow() - timedelta(seconds=1),
    )
    session.add(event)
    session.commit()
    fake = FakeIndex()
    summary = process_outbox(session, settings=settings, index=fake)
    assert summary["failed"] == 1
    assert fake.calls == []
    session.refresh(event)
    assert event.status == "failed"
    assert "unsupported" in (event.last_error or "").lower()


def test_missing_transaction_event_deletes_stale_points_and_marks_done(session, settings):
    workspace_id = f"ws-{uuid.uuid4().hex[:8]}"
    session.add(Workspace(id=workspace_id, name="W", base_currency="EUR"))
    missing_id = str(uuid.uuid4())
    event = OutboxEvent(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        event_type="index.transaction",
        entity_id=missing_id,
        revision=1,
        available_at=utcnow() - timedelta(seconds=1),
    )
    session.add(event)
    session.commit()
    fake = FakeIndex()
    summary = process_outbox(session, settings=settings, index=fake)
    assert summary["done"] == 1
    assert fake.calls == [("delete", workspace_id, "transaction", missing_id)]
    session.refresh(event)
    assert event.status == "done"


def test_process_outbox_aliases(session, settings):
    for function in (process_pending_outbox, process_pending_events):
        summary = function(session, settings=settings)
        assert summary["claimed"] == 0
        assert summary["done"] == 0


def test_worker_style_settings_only_call_opens_its_own_session(tmp_path, settings):
    """The API worker imports process_pending_outbox and calls it with settings."""

    from pvcfo.db.session import init_db, session_scope

    worker_settings = settings.model_copy(
        update={"database_url": f"sqlite:///{tmp_path / 'worker-style.db'}"}
    )
    init_db(worker_settings)
    with session_scope(worker_settings) as db:
        graph = _seed(db, with_doc_event=False)
    fake = FakeIndex()
    summary = process_pending_outbox(worker_settings, index=fake)
    assert summary["claimed"] == 1
    assert summary["done"] == 1
    assert summary["retried"] == 0
    with session_scope(worker_settings) as db:
        assert db.get(Document, graph.document_id).status == "INDEXED"
        event = db.get(OutboxEvent, graph.events[0].id)
        assert event.status == "done"
