"""Integration tests for the local Qdrant RAG index.

These tests require the Qdrant service configured by the application settings
(``settings.qdrant_url`` / ``settings.qdrant_api_key``).  Each test uses a
uniquely named throwaway collection and removes it afterwards, so the
production collection (``settings.qdrant_collection``) is never written to.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import date

import httpx
import pytest
from qdrant_client import QdrantClient
from qdrant_client import models as qmodels
from sqlalchemy.orm import sessionmaker

from pvcfo.config import get_settings
from pvcfo.db import base as db_base
from pvcfo.db.models import (
    Account,
    Document,
    DocumentChunk,
    ImportJob,
    OutboxEvent,
    Transaction,
    Workspace,
)
from pvcfo.db.session import create_engine_for_url
from pvcfo.rag.embeddings import HashingEmbedder
from pvcfo.rag.errors import RagCollectionMismatchError, RagUnavailableError
from pvcfo.rag.index import (
    PAYLOAD_KEYS,
    RagIndex,
    document_chunk_payload,
    point_id,
    rebuild_index,
    verify_index,
)
from pvcfo.rag.outbox import process_outbox
from pvcfo.rag.retrieval import search, search_response, search_with_lexical_boost

pytestmark = pytest.mark.integration


def _qdrant_reachable(base) -> bool:
    headers = {"api-key": base.qdrant_api_key} if base.qdrant_api_key else {}
    try:
        response = httpx.get(
            base.qdrant_url.rstrip("/") + "/collections", headers=headers, timeout=1.5
        )
        return response.status_code == 200
    except Exception:
        return False


_BASE_SETTINGS = get_settings()
if not _qdrant_reachable(_BASE_SETTINGS):
    pytest.skip(
        f"Local Qdrant is not reachable/authenticated at {_BASE_SETTINGS.qdrant_url}; "
        "start the local Qdrant service to run RAG integration tests",
        allow_module_level=True,
    )


@pytest.fixture()
def rag_settings(tmp_path):
    base = get_settings()
    collection = f"pvcfo_test_rag_{uuid.uuid4().hex}"
    settings = base.model_copy(
        update={
            "qdrant_collection": collection,
            "database_url": f"sqlite:///{tmp_path / 'rag-integration.db'}",
            "embedding_provider": "hashing",
            "embedding_dim": 384,
            "masking_salt": "rag-integration-salt",
            "local_llm_provider": "none",
            "rag_top_k": 10,
        }
    )
    assert settings.qdrant_collection != base.qdrant_collection
    yield settings
    # Cleanup only our unique test collection; never touch the production one.
    client = QdrantClient(
        url=settings.qdrant_url, api_key=settings.qdrant_api_key or None, timeout=5
    )
    try:
        if client.collection_exists(collection):
            client.delete_collection(collection)
    except Exception:
        pass
    finally:
        client.close()


@pytest.fixture()
def session(rag_settings):
    engine = create_engine_for_url(rag_settings.sqlalchemy_url)
    db_base.Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    db = factory()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _new_workspace(session, name: str = "Test") -> str:
    workspace_id = f"ws-{uuid.uuid4().hex[:10]}"
    session.add(
        Workspace(
            id=workspace_id,
            name=f"{name} {workspace_id}",
            base_currency="EUR",
            risk_profile="conservative",
        )
    )
    session.flush()
    return workspace_id


def _new_account(session, workspace_id: str) -> str:
    account_id = str(uuid.uuid4())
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
    return account_id


def _new_document(
    session,
    workspace_id: str,
    *,
    chunks: tuple[str, ...] = ("Rheinmarkt Monatsauszug Seite 1",),
    revision: int = 1,
    status: str = "INDEX_PENDING",
) -> Document:
    document = Document(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        kind="statement",
        filename="statement.pdf",
        mime_type="application/pdf",
        size_bytes=123,
        sha256=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
        storage_path="/tmp/statement.pdf",
        status=status,
        revision=revision,
    )
    session.add(document)
    session.flush()
    for index, text in enumerate(chunks):
        session.add(
            DocumentChunk(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                document_id=document.id,
                chunk_index=index,
                page=index + 1,
                text_masked=text,
                content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            )
        )
    session.flush()
    return document


def _new_transaction(
    session,
    workspace_id: str,
    account_id: str,
    *,
    document_id: str | None = None,
    counterparty: str = "Rheinmarkt",
    description: str = "Lastschrift IBAN DE89 3704 0044 0532 0130 00 max@example.com",
    category: str = "groceries",
    status: str = "committed",
    revision: int = 1,
    external_tx_id: str = "EXT-1",
    booking_date: date = date(2026, 1, 5),
    amount_minor: int = -24580,
) -> Transaction:
    transaction = Transaction(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        account_id=account_id,
        document_id=document_id,
        booking_date=booking_date,
        amount_minor=amount_minor,
        currency="EUR",
        category=category,
        counterparty_name=counterparty,
        reference="REF-" + uuid.uuid4().hex[:8],
        description=description,
        status=status,
        fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        external_tx_id=external_tx_id,
        revision=revision,
    )
    session.add(transaction)
    session.flush()
    return transaction


def _scroll_points(settings, workspace_id: str):
    client = QdrantClient(
        url=settings.qdrant_url, api_key=settings.qdrant_api_key or None, timeout=5
    )
    try:
        points, _ = client.scroll(
            settings.qdrant_collection,
            scroll_filter=qmodels.Filter(
                must=[
                    qmodels.FieldCondition(
                        key="workspace_id", match=qmodels.MatchValue(value=workspace_id)
                    )
                ]
            ),
            limit=256,
            with_payload=True,
            with_vectors=False,
        )
        return points
    finally:
        client.close()


def _direct_upsert(settings, point_id_value: str, text: str, payload: dict) -> None:
    index = RagIndex(settings=settings)
    vector = index.embedder.embed(text).tolist()
    index.client.upsert(
        settings.qdrant_collection,
        points=[qmodels.PointStruct(id=point_id_value, vector=vector, payload=payload)],
        wait=True,
    )


def test_ensure_collection_creates_cosine_and_requires_explicit_recreate(rag_settings):
    index = RagIndex(settings=rag_settings)
    first = index.ensure_collection()
    assert first["created"] is True
    assert first["dim"] == 384
    assert first["distance"] == "cosine"
    assert first["collection"] == rag_settings.qdrant_collection
    second = RagIndex(settings=rag_settings).ensure_collection()
    assert second["created"] is False
    # A different vector size is refused unless recreation is explicit.
    smaller = RagIndex(settings=rag_settings, embedder=HashingEmbedder(dim=32))
    with pytest.raises(RagCollectionMismatchError):
        smaller.ensure_collection()
    recreated = smaller.ensure_collection(recreate=True)
    assert recreated["created"] is True
    assert recreated["dim"] == 32
    # The stored collection really has the new size.
    info = smaller.client.get_collection(rag_settings.qdrant_collection)
    assert info.config.params.vectors.size == 32


def test_upsert_search_workspace_and_kind_filters_payload_and_masking(session, rag_settings):
    ws1 = _new_workspace(session, "One")
    acc1 = _new_account(session, ws1)
    doc1 = _new_document(
        session,
        ws1,
        chunks=(
            "Rheinmarkt Monatsauszug Seite 1",
            "Mietzahlung Wohnbau AG 1180 EUR",
        ),
    )
    tx1 = _new_transaction(
        session,
        ws1,
        acc1,
        document_id=doc1.id,
        counterparty="Rheinmarkt",
        description="Lastschrift IBAN DE89 3704 0044 0532 0130 00 max@example.com",
    )
    ws2 = _new_workspace(session, "Two")
    acc2 = _new_account(session, ws2)
    doc2 = _new_document(session, ws2, chunks=("Rheinmarkt Filiale Seite 1",))
    tx2 = _new_transaction(
        session,
        ws2,
        acc2,
        document_id=doc2.id,
        counterparty="Rheinmarkt",
        description="Lastschrift Rheinmarkt",
        external_tx_id="EXT-2",
    )
    session.commit()

    index = RagIndex(settings=rag_settings)
    index.ensure_collection()
    index.upsert_transaction(tx1, session=session)
    index.index_document(session, doc1.id)
    index.upsert_transaction(tx2, session=session)
    index.index_document(session, doc2.id)

    results = search("Rheinmarkt groceries", workspace_id=ws1, settings=rag_settings, top_k=10)
    assert results, "expected retrieval results for workspace 1"
    assert {item["entity_id"] for item in results} <= {tx1.id, doc1.id}
    assert {item["kind"] for item in results} == {"transaction", "document"}
    assert doc2.id not in {item["entity_id"] for item in results}
    assert "EXT-2" not in {item["external_tx_id"] for item in results}
    for item in results:
        assert set(item) == {
            "kind",
            "entity_id",
            "external_tx_id",
            "document_id",
            "snippet",
            "score",
            "date",
            "category",
            "page",
            "chunk_index",
        }
        assert "DE89" not in item["snippet"]
        assert "max@example.com" not in item["snippet"]

    # Kind filters.
    tx_results = search(
        "Rheinmarkt", workspace_id=ws1, kind="transaction", settings=rag_settings, top_k=10
    )
    assert len(tx_results) == 1
    assert tx_results[0]["entity_id"] == tx1.id
    assert tx_results[0]["external_tx_id"] == "EXT-1"
    assert tx_results[0]["category"] == "groceries"
    doc_results = search(
        "Rheinmarkt", workspace_id=ws1, kind="document", settings=rag_settings, top_k=10
    )
    assert {item["entity_id"] for item in doc_results} == {doc1.id}
    assert all(item["kind"] == "document" for item in doc_results)

    # The other workspace is retrievable only with its own id.
    other = search("Rheinmarkt", workspace_id=ws2, settings=rag_settings, top_k=10)
    assert other
    assert {item["entity_id"] for item in other} <= {tx2.id, doc2.id}
    assert tx1.id not in {item["entity_id"] for item in other}

    # Stored payloads follow the contract schema exactly and are masked.
    points = _scroll_points(rag_settings, ws1)
    assert len(points) == 3  # 1 transaction + 2 chunks
    by_id = {str(point.id): point for point in points}
    tx_point = by_id[point_id(ws1, "transaction", tx1.id, tx1.revision, 0)]
    assert tuple(tx_point.payload.keys()) == PAYLOAD_KEYS
    assert tx_point.payload["external_tx_id"] == "EXT-1"
    assert tx_point.payload["document_id"] == doc1.id
    assert tx_point.payload["document_sha256"] == doc1.sha256
    assert tx_point.payload["date"] == "2026-01-05"
    assert tx_point.payload["currency"] == "EUR"
    assert tx_point.payload["category"] == "groceries"
    assert tx_point.payload["text_masked"].startswith("date: 2026-01-05")
    assert "Rheinmarkt" in tx_point.payload["text_masked"]
    serialized = json.dumps(tx_point.payload)
    assert "DE89" not in serialized
    assert "max@example.com" not in serialized
    for point in points:
        assert tuple(point.payload.keys()) == PAYLOAD_KEYS
        assert point.payload["workspace_id"] == ws1
    doc_point = next(point for point in points if point.payload["kind"] == "document")
    assert doc_point.payload["entity_id"] == doc1.id
    assert doc_point.payload["document_id"] == doc1.id

    # top_k and lexical boost hook obey the requested limits.
    limited = search("Rheinmarkt", workspace_id=ws1, settings=rag_settings, top_k=1)
    assert len(limited) == 1
    api_shape = search_response(
        "Rheinmarkt", workspace_id=ws1, settings=rag_settings, top_k=2
    )
    assert set(api_shape) == {"results", "took_ms", "embedding"}
    assert api_shape["embedding"] == {"provider": "hashing", "dim": 384}
    assert api_shape["took_ms"] >= 0.0
    assert api_shape["results"]
    assert all(
        set(item)
        == {
            "kind",
            "entity_id",
            "external_tx_id",
            "document_id",
            "snippet",
            "score",
            "date",
            "category",
        }
        for item in api_shape["results"]
    )
    rag_limited = rag_settings.model_copy(update={"rag_top_k": 1})
    assert len(search("Rheinmarkt", workspace_id=ws1, settings=rag_limited)) == 1
    boosted = search_with_lexical_boost(
        "Rheinmarkt", workspace_id=ws1, settings=rag_settings, top_k=2
    )
    assert len(boosted) <= 2


def test_revision_upsert_prunes_old_points_and_delete_entity(session, rag_settings):
    ws = _new_workspace(session)
    account = _new_account(session, ws)
    document = _new_document(
        session, ws, chunks=("Rheinmarkt Auszug Revision eins", "Mietzahlung Wohnbau AG")
    )
    tx = _new_transaction(session, ws, account, document_id=document.id, revision=1)
    session.commit()
    index = RagIndex(settings=rag_settings)
    index.upsert_transaction(tx, session=session)
    index.index_document(session, document.id)
    initial = _scroll_points(rag_settings, ws)
    assert len(initial) == 3
    old_tx_point = point_id(ws, "transaction", tx.id, 1, 0)
    old_doc_point = point_id(ws, "document", document.id, 1, 0)

    # New transaction revision replaces the old point and content.
    tx.revision = 2
    tx.counterparty_name = "Wohnbau AG"
    tx.description = "Mietzahlung"
    tx.category = "housing"
    session.commit()
    result = index.upsert_transaction(tx, session=session)
    assert result["action"] == "upserted"
    assert result["pruned"] == 1
    points = _scroll_points(rag_settings, ws)
    ids = {str(point.id) for point in points}
    assert old_tx_point not in ids
    assert point_id(ws, "transaction", tx.id, 2, 0) in ids
    assert len(points) == 3
    found = search("Wohnbau Mietzahlung", workspace_id=ws, kind="transaction", settings=rag_settings)
    assert len(found) == 1
    assert found[0]["entity_id"] == tx.id
    assert found[0]["category"] == "housing"

    # Re-indexing a document with a new revision removes old chunk points.
    old_chunk = session.query(DocumentChunk).filter_by(document_id=document.id, chunk_index=0).one()
    old_chunk.text_masked = "Rheinmarkt Auszug Revision zwei"
    document.revision = 2
    session.commit()
    index.index_document(session, document.id)
    ids = {str(point.id) for point in _scroll_points(rag_settings, ws)}
    assert old_doc_point not in ids
    assert point_id(ws, "document", document.id, 2, 0) in ids
    assert point_id(ws, "document", document.id, 2, 1) in ids
    assert point_id(ws, "document", document.id, 1, 1) not in ids

    # Explicit entity deletion removes all revisions/chunks of that entity only.
    assert index.delete_entity(ws, "transaction", tx.id) == 1
    remaining = search("Wohnbau", workspace_id=ws, kind="transaction", settings=rag_settings)
    assert remaining == []
    assert index.delete_entity(ws, "transaction", tx.id) == 0
    assert index.delete_entity(ws, "document", document.id) == 2
    assert search("Rheinmarkt", workspace_id=ws, settings=rag_settings) == []


def test_retrieval_deduplicates_same_entity_and_chunk(session, rag_settings):
    ws = _new_workspace(session)
    document = _new_document(
        session, ws, chunks=("Rheinmarkt Wochenmarkt Einkauf Seite eins",)
    )
    session.commit()
    index = RagIndex(settings=rag_settings)
    index.ensure_collection()
    index.index_document(session, document.id)
    chunk = session.query(DocumentChunk).filter_by(document_id=document.id).one()
    payload = document_chunk_payload(chunk, document, settings=rag_settings)
    # Simulate a stale duplicate from an old revision that was not pruned.
    duplicate = dict(payload)
    duplicate["revision"] = 99
    _direct_upsert(
        rag_settings,
        point_id(ws, "document", document.id, 99, chunk.chunk_index),
        payload["text_masked"],
        duplicate,
    )
    assert len(_scroll_points(rag_settings, ws)) == 2
    results = search("Rheinmarkt", workspace_id=ws, kind="document", settings=rag_settings)
    matching = [r for r in results if r["entity_id"] == document.id and r["chunk_index"] == 0]
    assert len(matching) == 1
    boosted = search_with_lexical_boost(
        "Rheinmarkt", workspace_id=ws, kind="document", settings=rag_settings
    )
    assert len([r for r in boosted if r["entity_id"] == document.id and r["chunk_index"] == 0]) == 1


def test_rebuild_index_removes_stale_points_verifies_manifest_and_respects_workspaces(
    session, rag_settings
):
    ws1 = _new_workspace(session, "Rebuild")
    account1 = _new_account(session, ws1)
    doc1 = _new_document(session, ws1, chunks=("Rheinmarkt Seite eins", "Wohnbau Miete Seite zwei"))
    committed = _new_transaction(
        session, ws1, account1, document_id=doc1.id, counterparty="Rheinmarkt", status="committed"
    )
    uncommitted = _new_transaction(
        session,
        ws1,
        account1,
        document_id=doc1.id,
        counterparty="Gehaltsvorschuss",
        status="pending",
        external_tx_id="PENDING-1",
    )

    ws2 = _new_workspace(session, "Other")
    account2 = _new_account(session, ws2)
    doc2 = _new_document(session, ws2, chunks=("Rheinmarkt anderer Workspace",))
    tx2 = _new_transaction(session, ws2, account2, document_id=doc2.id, counterparty="Rheinmarkt")
    events = [
        OutboxEvent(
            id=str(uuid.uuid4()),
            workspace_id=ws1,
            event_type="index.transaction",
            entity_id=committed.id,
            revision=1,
        ),
        OutboxEvent(
            id=str(uuid.uuid4()),
            workspace_id=ws1,
            event_type="index.document",
            entity_id=doc1.id,
            revision=1,
        ),
    ]
    session.add_all(events)
    session.commit()

    index = RagIndex(settings=rag_settings)
    index.ensure_collection()
    # Pre-populate ws2 and then remove ws1 stray/old points through rebuild.
    index.upsert_transaction(tx2, session=session)
    index.index_document(session, doc2.id)
    stale_payload = {
        "workspace_id": ws1,
        "kind": "transaction",
        "entity_id": "stale-entity",
        "revision": 1,
        "chunk_index": 0,
        "text_masked": "stale Rheinmarkt point",
    }
    _direct_upsert(
        rag_settings, point_id(ws1, "transaction", "stale-entity", 1, 0), "stale", stale_payload
    )

    summary = rebuild_index(session, ws1, settings=rag_settings)
    expected_count = 1 + 2  # committed transaction + two document chunks
    assert summary["point_count"] == expected_count
    assert summary["upserted"] == expected_count
    assert summary["deleted"] == 1
    assert summary["transactions"] == 1
    assert summary["chunks"] == 2
    assert summary["verified"] is True
    assert summary["manifest"]["point_count"] == expected_count
    assert summary["manifest"] == summary["expected_manifest"]
    assert set(summary["manifest"]) == {"point_count", "digest"}

    ws1_points = _scroll_points(rag_settings, ws1)
    assert len(ws1_points) == expected_count
    assert {point.payload["entity_id"] for point in ws1_points} == {committed.id, doc1.id}
    # Non-committed transactions are not in the authoritative index.
    assert uncommitted.id not in {point.payload["entity_id"] for point in ws1_points}
    assert not any(
        point.payload["external_tx_id"] == "PENDING-1" for point in ws1_points
    )
    # Other workspaces are not affected by rebuilding ws1.
    ws2_points = _scroll_points(rag_settings, ws2)
    assert len(ws2_points) == 2
    assert search("Rheinmarkt", workspace_id=ws2, settings=rag_settings)

    verification = verify_index(session, ws1, settings=rag_settings)
    assert verification["verified"] is True
    assert verification["manifest"] == summary["manifest"]

    # Tampering with the index is detected by the content-hash manifest and
    # fixed by the next authoritative rebuild.
    _direct_upsert(
        rag_settings,
        point_id(ws1, "transaction", "tampered", 1, 0),
        "tampered",
        {**stale_payload, "entity_id": "tampered"},
    )
    tampered = verify_index(session, ws1, settings=rag_settings)
    assert tampered["verified"] is False
    repaired = rebuild_index(session, ws1, settings=rag_settings)
    assert repaired["deleted"] == 1
    assert repaired["verified"] is True
    assert verify_index(session, ws1, settings=rag_settings)["verified"] is True

    # Indexing a new authoritative chunk changes the manifest and is picked up.
    session.add(
        DocumentChunk(
            id=str(uuid.uuid4()),
            workspace_id=ws1,
            document_id=doc1.id,
            chunk_index=2,
            page=3,
            text_masked="Neue Seite drei",
            content_hash=hashlib.sha256(b"new-chunk").hexdigest(),
        )
    )
    session.commit()
    updated = rebuild_index(session, ws1, settings=rag_settings)
    assert updated["point_count"] == expected_count + 1
    assert updated["manifest"]["digest"] != repaired["manifest"]["digest"]
    assert updated["verified"] is True

    # Outbox events are still pending (rebuild does not consume them) and the
    # real outbox worker can process them end-to-end.
    process_summary = process_outbox(session, settings=rag_settings, limit=10)
    assert process_summary["claimed"] == 2
    assert process_summary["done"] == 2
    assert process_summary["retried"] == 0
    for event in events:
        session.refresh(event)
        assert event.status == "done"
    session.refresh(doc1)
    assert doc1.status == "INDEXED"


def test_outbox_end_to_end_marks_document_indexed(session, rag_settings):
    ws = _new_workspace(session)
    account = _new_account(session, ws)
    doc = _new_document(
        session,
        ws,
        chunks=(
            "Rheinmarkt Monatsauszug Seite 1",
            "Mietzahlung Wohnbau AG 1180 EUR",
        ),
    )
    tx = _new_transaction(
        session,
        ws,
        account,
        document_id=doc.id,
        counterparty="Rheinmarkt",
        description="Lastschrift IBAN DE89 3704 0044 0532 0130 00 max@example.com",
    )
    job = ImportJob(
        id=str(uuid.uuid4()),
        workspace_id=ws,
        document_id=doc.id,
        kind="statement",
        status="INDEX_PENDING",
        auto_commit=True,
        correlation_id=str(uuid.uuid4()),
    )
    events = [
        OutboxEvent(
            id=str(uuid.uuid4()),
            workspace_id=ws,
            event_type="index.transaction",
            entity_id=tx.id,
            revision=tx.revision,
        ),
        OutboxEvent(
            id=str(uuid.uuid4()),
            workspace_id=ws,
            event_type="index.document",
            entity_id=doc.id,
            revision=doc.revision,
        ),
    ]
    session.add(job)
    session.add_all(events)
    session.commit()

    summary = process_outbox(session, settings=rag_settings, limit=10)
    assert summary["claimed"] == 2
    assert summary["done"] == 2
    assert summary["failed"] == 0
    assert summary["retried"] == 0
    assert summary["qdrant_available"] is True
    for event in events:
        session.refresh(event)
        assert event.status == "done"
        assert event.last_error is None
    session.refresh(doc)
    session.refresh(job)
    assert doc.status == "INDEXED"
    assert job.status == "INDEXED"
    results = search("Rheinmarkt", workspace_id=ws, settings=rag_settings, top_k=10)
    assert {item["entity_id"] for item in results} == {tx.id, doc.id}
    assert verify_index(session, ws, settings=rag_settings)["verified"] is True
    # Outbox processing is idempotent: no events left to claim.
    assert process_outbox(session, settings=rag_settings)["claimed"] == 0


def test_search_raises_typed_unavailable_when_qdrant_cannot_be_reached(session):
    settings = get_settings().model_copy(
        update={
            "qdrant_url": "http://127.0.0.1:1",
            "qdrant_collection": "pvcfo_unreachable_test",
            "embedding_provider": "hashing",
        }
    )
    ws = _new_workspace(session)
    session.commit()
    with pytest.raises(RagUnavailableError):
        search("anything", workspace_id=ws, settings=settings)
