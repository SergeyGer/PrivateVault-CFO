"""Real local-Ollama integration test for embeddings, outbox and retrieval.

Skipped when the local Ollama service is unreachable or the configured
embedding model is not installed.  It never calls a cloud endpoint and uses a
unique throwaway Qdrant collection.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import date

import httpx
import pytest
from qdrant_client import QdrantClient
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
from pvcfo.rag.embeddings import OllamaEmbedder, get_embedder
from pvcfo.rag.index import RagIndex
from pvcfo.rag.outbox import process_outbox
from pvcfo.rag.retrieval import search_hybrid_reranked

pytestmark = pytest.mark.integration


def _ollama_ready(base_url: str, model: str) -> tuple[bool, str]:
    try:
        response = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=2.0, trust_env=False)
        response.raise_for_status()
        tags = response.json().get("models", [])
    except Exception as exc:  # noqa: BLE001
        return False, f"local Ollama is not reachable at {base_url}: {type(exc).__name__}"
    names = {str(item.get("name") or "") for item in tags}
    if not any(name == model or name.startswith(model + ":") for name in names):
        return False, f"model {model!r} is not installed in local Ollama"
    return True, ""


def _options() -> dict[str, int]:
    defaults = {"num_thread": 2, "num_ctx": 1024, "num_batch": 384}
    env_names = {
        "num_thread": "PVC_FO_TEST_OLLAMA_NUM_THREAD",
        "num_ctx": "PVC_FO_TEST_OLLAMA_NUM_CTX",
        "num_batch": "PVC_FO_TEST_OLLAMA_NUM_BATCH",
    }
    values: dict[str, int] = {}
    for option, env_name in env_names.items():
        raw = os.environ.get(env_name)
        values[option] = int(raw) if raw else defaults[option]
    return values


def _new_workspace(session) -> str:
    workspace_id = f"ws-{uuid.uuid4().hex[:10]}"
    session.add(
        Workspace(
            id=workspace_id,
            name=f"Ollama integration {workspace_id}",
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


def _new_document(session, workspace_id: str) -> Document:
    document = Document(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        kind="statement",
        filename="statement.pdf",
        mime_type="application/pdf",
        size_bytes=123,
        sha256=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
        storage_path="/tmp/statement.pdf",
        status="INDEX_PENDING",
        revision=1,
    )
    session.add(document)
    session.flush()
    for index, text in enumerate(
        ("Rheinmarkt Monatsauszug Seite 1", "Mietzahlung Wohnbau AG 1180 EUR")
    ):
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


def _new_transaction(session, workspace_id: str, account_id: str, document_id: str) -> Transaction:
    transaction = Transaction(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        account_id=account_id,
        document_id=document_id,
        booking_date=date(2026, 1, 5),
        amount_minor=-24580,
        currency="EUR",
        category="groceries",
        counterparty_name="Rheinmarkt",
        reference="REF-OLLAMA",
        description="Lastschrift Rheinmarkt",
        status="committed",
        fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        external_tx_id="EXT-OLLAMA-1",
        revision=1,
    )
    session.add(transaction)
    session.flush()
    return transaction


def test_real_ollama_embedding_outbox_and_reranked_retrieval(tmp_path):
    base = get_settings()
    base_url = os.environ.get("PVC_FO_TEST_OLLAMA_BASE_URL") or base.local_llm_base_url
    model = os.environ.get("PVC_FO_TEST_OLLAMA_MODEL") or "bge-m3"
    available, reason = _ollama_ready(base_url, model)
    if not available:
        pytest.skip(reason)

    collection = f"pvcfo_test_ollama_{uuid.uuid4().hex[:10]}"
    settings = base.model_copy(
        update={
            "qdrant_collection": collection,
            "embedding_provider": "ollama",
            "embedding_model": model,
            "embedding_dim": 1024,
            "local_llm_base_url": base_url,
            "local_llm_timeout_seconds": 900.0,
            "masking_salt": "rag-ollama-integration-salt",
            "rag_rerank_enabled": True,
            "rag_rerank_candidates": 20,
            "rag_top_k": 5,
        }
    )
    assert isinstance(get_embedder(settings), OllamaEmbedder)

    engine = create_engine_for_url(f"sqlite:///{tmp_path / 'ollama-integration.db'}")
    db_base.Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = factory()
    index = None
    try:
        workspace_id = _new_workspace(session)
        account_id = _new_account(session, workspace_id)
        document = _new_document(session, workspace_id)
        transaction = _new_transaction(session, workspace_id, account_id, document.id)
        job = ImportJob(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            document_id=document.id,
            kind="statement",
            status="INDEX_PENDING",
            auto_commit=True,
            correlation_id=str(uuid.uuid4()),
        )
        events = [
            OutboxEvent(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                event_type="index.transaction",
                entity_id=transaction.id,
                revision=transaction.revision,
            ),
            OutboxEvent(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                event_type="index.document",
                entity_id=document.id,
                revision=document.revision,
            ),
        ]
        session.add(job)
        session.add_all(events)
        session.commit()

        embedder = OllamaEmbedder(
            base_url=base_url,
            model=model,
            dim=1024,
            timeout=900.0,
            options=_options(),
        )
        index = RagIndex(settings=settings, collection=collection, embedder=embedder, timeout=10.0)
        summary = process_outbox(session, settings=settings, limit=10, index=index)
        assert summary["claimed"] == 2
        assert summary["done"] == 2, summary
        assert summary["qdrant_available"] is True
        session.refresh(document)
        session.refresh(job)
        assert document.status == "INDEXED"
        assert job.status == "INDEXED"
        assert index.verify_index(session, workspace_id)["verified"] is True

        tx_results = search_hybrid_reranked(
            "Rheinmarkt",
            workspace_id=workspace_id,
            kind="transaction",
            top_k=5,
            settings=settings,
            index=index,
        )
        doc_results = search_hybrid_reranked(
            "Rheinmarkt",
            workspace_id=workspace_id,
            kind="document",
            top_k=5,
            settings=settings,
            index=index,
        )
        assert tx_results and tx_results[0]["external_tx_id"] == "EXT-OLLAMA-1"
        assert doc_results and doc_results[0]["document_id"] == document.id
        assert all(item["workspace_id"] == workspace_id for item in tx_results + doc_results)
    finally:
        if index is not None:
            index.close()
        try:
            session.close()
            engine.dispose()
        except Exception:  # noqa: BLE001
            pass
        client = QdrantClient(
            url=settings.qdrant_url, api_key=settings.qdrant_api_key or None, timeout=5
        )
        try:
            if client.collection_exists(collection):
                client.delete_collection(collection)
        finally:
            client.close()
