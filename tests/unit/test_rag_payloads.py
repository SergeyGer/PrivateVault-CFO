"""Unit tests for index payload construction, point IDs, manifests and errors."""

from __future__ import annotations

import uuid
from datetime import date
from types import SimpleNamespace

import pytest
from qdrant_client import models as qmodels

from pvcfo.config import get_settings
from pvcfo.rag.embeddings import HashingEmbedder
from pvcfo.rag.errors import RagCollectionMismatchError, RagUnavailableError
from pvcfo.rag.index import (
    PAYLOAD_KEYS,
    RagIndex,
    build_manifest,
    document_chunk_payload,
    payload_hash,
    point_id,
    transaction_index_text,
    transaction_payload,
)


def _settings(**updates):
    base = get_settings()
    defaults = {
        "embedding_provider": "hashing",
        "embedding_dim": 384,
        "masking_salt": "payload-test-salt",
        "local_llm_provider": "none",
    }
    defaults.update(updates)
    return base.model_copy(update=defaults)


class FakeClient:
    """Minimal in-memory Qdrant-like client for unit tests."""

    def __init__(self, *, fail: bool = False, size: int = 384):
        self.fail = fail
        self.size = size
        self.created = False

    def collection_exists(self, name):
        if self.fail:
            raise RuntimeError("qdrant down")
        return self.created

    def get_collection(self, name):
        if self.fail:
            raise RuntimeError("qdrant down")
        return SimpleNamespace(
            config=SimpleNamespace(
                params=SimpleNamespace(
                    vectors=qmodels.VectorParams(size=self.size, distance=qmodels.Distance.COSINE)
                )
            )
        )

    def create_collection(self, name, vectors_config=None):
        if self.fail:
            raise RuntimeError("qdrant down")
        self.created = True
        self.size = vectors_config.size
        return True

    def delete_collection(self, name):
        self.created = False
        return True


def _transaction(**overrides):
    values = {
        "id": str(uuid.uuid4()),
        "workspace_id": "ws-1",
        "document_id": "doc-1",
        "external_tx_id": "EXT-42",
        "booking_date": date(2026, 1, 5),
        "currency": "EUR",
        "category": "groceries",
        "counterparty_name": "Rheinmarkt",
        "description": "Lastschrift IBAN DE89 3704 0044 0532 0130 00 max@example.com",
        "revision": 2,
        "status": "committed",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def _document(**overrides):
    values = {
        "id": str(uuid.uuid4()),
        "workspace_id": "ws-1",
        "sha256": "a" * 64,
        "revision": 3,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_transaction_payload_schema_masking_and_external_id():
    settings = _settings()
    tx = _transaction()
    document = _document(id="doc-1")
    payload = transaction_payload(tx, document=document, settings=settings)
    assert tuple(payload.keys()) == PAYLOAD_KEYS
    assert payload["kind"] == "transaction"
    assert payload["entity_id"] == tx.id
    assert payload["external_tx_id"] == "EXT-42"
    assert payload["document_id"] == document.id
    assert payload["document_sha256"] == document.sha256
    assert payload["revision"] == 2
    assert payload["chunk_index"] == 0
    assert payload["date"] == "2026-01-05"
    assert payload["currency"] == "EUR"
    assert payload["category"] == "groceries"
    assert payload["source"] == "transaction"
    assert "Rheinmarkt" in payload["text_masked"]
    assert "Lastschrift" in payload["text_masked"]
    for raw in ("DE89 3704", "DE89370400440532013000", "max@example.com"):
        assert raw not in payload["text_masked"]
    # Amounts/references are not embedded; only structured external ID is kept.
    assert "amount" not in payload["text_masked"].lower()


def test_transaction_payload_without_document_has_null_document_fields():
    payload = transaction_payload(_transaction(document_id=None), document=None, settings=_settings())
    assert payload["document_id"] is None
    assert payload["document_sha256"] is None


def test_document_chunk_payload_schema_and_masking():
    settings = _settings()
    document = _document()
    chunk = SimpleNamespace(
        id=str(uuid.uuid4()),
        workspace_id="ws-1",
        document_id=document.id,
        chunk_index=4,
        page=7,
        text_masked="Kontoauszug max@example.com IBAN DE89 3704 0044 0532 0130 00",
    )
    payload = document_chunk_payload(chunk, document, settings=settings)
    assert tuple(payload.keys()) == PAYLOAD_KEYS
    assert payload["kind"] == "document"
    assert payload["entity_id"] == document.id
    assert payload["document_id"] == document.id
    assert payload["document_sha256"] == document.sha256
    assert payload["revision"] == 3
    assert payload["page"] == 7
    assert payload["chunk_index"] == 4
    assert payload["source"] == "document"
    assert payload["external_tx_id"] is None
    assert payload["category"] is None
    assert "max@example.com" not in payload["text_masked"]
    assert "DE89 3704" not in payload["text_masked"]


def test_point_ids_are_deterministic_uuid5_and_context_sensitive():
    first = point_id("ws", "transaction", "entity", 1, 0)
    assert first == point_id("ws", "transaction", "entity", 1, 0)
    assert uuid.UUID(first).version == 5
    variants = {
        point_id("ws2", "transaction", "entity", 1, 0),
        point_id("ws", "document", "entity", 1, 0),
        point_id("ws", "transaction", "entity2", 1, 0),
        point_id("ws", "transaction", "entity", 2, 0),
        point_id("ws", "transaction", "entity", 1, 1),
    }
    assert first not in variants
    assert len(variants) == 5


def test_manifest_is_order_independent_content_sensitive_and_exact_shape():
    points = [
        ("id-b", {"text_masked": "b", "revision": 1}),
        ("id-a", {"text_masked": "a", "revision": 1}),
    ]
    manifest = build_manifest(points)
    assert set(manifest) == {"point_count", "digest"}
    assert manifest["point_count"] == 2
    assert manifest == build_manifest(list(reversed(points)))
    changed = [("id-b", {"text_masked": "changed", "revision": 1}), points[1]]
    assert build_manifest(changed)["digest"] != manifest["digest"]
    assert build_manifest([])["point_count"] == 0
    assert payload_hash({"a": 1}) == payload_hash({"a": 1})
    assert payload_hash({"a": 1}) != payload_hash({"a": 2})


def test_ensure_collection_maps_qdrant_failure_to_typed_error():
    index = RagIndex(
        settings=_settings(), embedder=HashingEmbedder(384), client=FakeClient(fail=True), collection="c"
    )
    with pytest.raises(RagUnavailableError):
        index.ensure_collection()


def test_ensure_collection_mismatch_raises_typed_error_unless_recreate():
    client = FakeClient(size=8)
    client.created = True
    index = RagIndex(
        settings=_settings(), embedder=HashingEmbedder(384), client=client, collection="c"
    )
    with pytest.raises(RagCollectionMismatchError):
        index.ensure_collection()
    result = index.ensure_collection(recreate=True)
    assert result["created"] is True
    assert result["dim"] == 384
    assert client.size == 384


def test_non_committed_transaction_is_not_indexed_but_deleted():
    class DeleteClient(FakeClient):
        def __init__(self):
            super().__init__()
            self.created = True
            self.deleted = []

        def scroll(self, *args, **kwargs):
            return ([], None)

        def delete(self, *args, **kwargs):
            self.deleted.append(kwargs)
            return SimpleNamespace()

    client = DeleteClient()
    index = RagIndex(
        settings=_settings(), embedder=HashingEmbedder(384), client=client, collection="c"
    )
    tx = _transaction(status="void")
    result = index.upsert_transaction(tx)
    assert result["action"] == "deleted"
    assert client.deleted == []  # no existing points, so no delete call


def test_transaction_index_text_contains_fields_and_masks_pii():
    masked = transaction_index_text(_transaction(), settings=_settings())
    assert "Rheinmarkt" in masked
    assert "groceries" in masked
    assert "2026-01-05" in masked
    assert "EUR" in masked
    assert "Lastschrift" in masked
    assert "max@example.com" not in masked
    assert "DE89 3704" not in masked
