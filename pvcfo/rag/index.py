"""Qdrant index for masked transactions and document chunks.

Design
------
* Only masked text is indexed.  Transaction text is built from description,
  counterparty, category, date and currency and passed through the masking
  helper; document chunks are taken from ``DocumentChunk.text_masked`` and
  passed through the helper once more as defence in depth.
* Point IDs are deterministic UUID5 values of
  ``(workspace, kind, entity, revision, chunk)`` so retries/upserts are
  idempotent.
* The payload schema is fixed by ``docs/engineering-contracts.md`` section 7.
* Qdrant failures are mapped to :class:`RagUnavailableError`; ledger code never
  sees a third-party exception and can treat RAG as best effort.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import uuid
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from typing import Any

import numpy as np
from qdrant_client import QdrantClient
from qdrant_client import models as qmodels
from sqlalchemy import select
from sqlalchemy.orm import Session

from pvcfo.config import Settings, get_settings
from pvcfo.db.models import Document, DocumentChunk, Transaction
from pvcfo.rag.embeddings import Embedder, get_embedder, mask_text_for_index
from pvcfo.rag.errors import (
    RagCollectionError,
    RagCollectionMismatchError,
    RagConfigError,
    RagError,
    RagIndexVerificationError,
    RagUnavailableError,
    RagValidationError,
)

# Payload fields required by engineering-contracts §7.  Keep this tuple in sync
# with the payload builders below and with docs/rag.md.
PAYLOAD_KEYS: tuple[str, ...] = (
    "workspace_id",
    "kind",
    "entity_id",
    "external_tx_id",
    "document_id",
    "document_sha256",
    "revision",
    "page",
    "chunk_index",
    "date",
    "currency",
    "category",
    "text_masked",
    "source",
)

KINDS: tuple[str, ...] = ("transaction", "document")
VECTOR_DISTANCE = "cosine"

# Dedicated namespace: UUID5(namespace, "workspace|kind|entity|revision|chunk").
_POINT_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "pvcfo/rag/point/v1")
_SCROLL_BATCH = 256
_UPSERT_BATCH = 128


def point_id(workspace_id: str, kind: str, entity_id: str, revision: int, chunk_index: int = 0) -> str:
    """Deterministic Qdrant point ID (UUID5 string)."""

    name = f"{workspace_id}|{kind}|{entity_id}|{int(revision)}|{int(chunk_index)}"
    return str(uuid.uuid5(_POINT_NAMESPACE, name))


def payload_hash(payload: dict[str, Any]) -> str:
    """SHA-256 of a payload in canonical JSON form."""

    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_manifest(points: Iterable[Any]) -> dict[str, Any]:
    """Build the deterministic content manifest for index points.

    ``points`` may be Qdrant ``PointStruct``/``Record`` objects, ``(id, payload)``
    tuples, or dicts with ``id`` and ``payload`` keys.  The digest is SHA-256 of
    the newline-joined, id-sorted strings ``"<point_id>:<payload_sha256>"``.
    The manifest contains exactly ``point_count`` and ``digest``.
    """

    rows: list[tuple[str, str]] = []
    for item in points:
        if isinstance(item, (tuple, list)) and len(item) == 2:
            pid, payload = item
            payload = payload or {}
        elif isinstance(item, dict):
            pid = item.get("id")
            payload = item.get("payload") or {}
        else:
            pid = getattr(item, "id", None)
            payload = getattr(item, "payload", None) or {}
        if pid is None:
            raise RagValidationError("Manifest point has no id")
        rows.append((str(pid), payload_hash(payload if isinstance(payload, dict) else {})))
    rows.sort(key=lambda row: row[0])
    joined = "\n".join(f"{pid}:{digest}" for pid, digest in rows)
    return {
        "point_count": len(rows),
        "digest": hashlib.sha256(joined.encode("utf-8")).hexdigest(),
    }


def _iso_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)


def _chunks(items: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def transaction_index_text(transaction: Any, *, settings: Settings | None = None) -> str:
    """Return the masked indexing text for a transaction.

    Includes description, counterparty, category, date and currency.  Amounts,
    references and external IDs are deliberately not embedded; the external ID
    is stored only in the structured payload.
    """

    settings = settings or get_settings()
    parts: list[tuple[str, Any]] = (
        ("date", _iso_date(getattr(transaction, "booking_date", None))),
        ("currency", getattr(transaction, "currency", None)),
        ("category", getattr(transaction, "category", None)),
        ("counterparty", getattr(transaction, "counterparty_name", None)),
        ("description", getattr(transaction, "description", None)),
    )
    lines = [f"{label}: {value}" for label, value in parts if value not in (None, "")]
    return mask_text_for_index("\n".join(lines), settings=settings)


def transaction_payload(
    transaction: Any,
    *,
    document: Document | None = None,
    settings: Settings | None = None,
    page: int | None = None,
) -> dict[str, Any]:
    """Build the exact §7 payload for a transaction point."""

    settings = settings or get_settings()
    document_id = getattr(transaction, "document_id", None)
    doc_sha = getattr(document, "sha256", None) if document is not None else None
    payload = {
        "workspace_id": transaction.workspace_id,
        "kind": "transaction",
        "entity_id": transaction.id,
        "external_tx_id": getattr(transaction, "external_tx_id", None),
        "document_id": document_id,
        "document_sha256": doc_sha if document_id else None,
        "revision": int(getattr(transaction, "revision", 1) or 1),
        "page": page,
        "chunk_index": 0,
        "date": _iso_date(getattr(transaction, "booking_date", None)),
        "currency": getattr(transaction, "currency", None),
        "category": getattr(transaction, "category", None),
        "text_masked": transaction_index_text(transaction, settings=settings),
        "source": "transaction",
    }
    return _checked_payload(payload)


def _document_date_currency(document: Any) -> tuple[str | None, str | None]:
    """Document period end (or explicit date) and currency from extraction metadata.

    The Qdrant schema keeps ``date``/``currency`` for both point kinds.  For
    document chunks these are populated from the document's extracted period
    and currency when known; older documents without that metadata stay null.
    """

    meta = getattr(document, "extraction_meta", None)
    if not isinstance(meta, dict):
        return None, None
    date_value = meta.get("date") or meta.get("document_date")
    period = meta.get("period")
    if date_value is None and isinstance(period, dict):
        date_value = period.get("end") or period.get("start")
    currency = meta.get("currency")
    return _iso_date(date_value), (str(currency) if currency else None)


def document_chunk_payload(
    chunk: Any,
    document: Any,
    *,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Build the exact §7 payload for a document chunk point."""

    settings = settings or get_settings()
    document_date, document_currency = _document_date_currency(document)
    payload = {
        "workspace_id": getattr(chunk, "workspace_id", None),
        "kind": "document",
        "entity_id": getattr(document, "id", None),
        "external_tx_id": None,
        "document_id": getattr(document, "id", None),
        "document_sha256": getattr(document, "sha256", None),
        "revision": int(getattr(document, "revision", 1) or 1),
        "page": getattr(chunk, "page", None),
        "chunk_index": int(getattr(chunk, "chunk_index", 0) or 0),
        "date": document_date,
        "currency": document_currency,
        "category": None,
        "text_masked": mask_text_for_index(getattr(chunk, "text_masked", "") or "", settings=settings),
        "source": "document",
    }
    return _checked_payload(payload)


def _checked_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if tuple(payload.keys()) != PAYLOAD_KEYS:
        raise RagValidationError("RAG payload does not match the contract schema")
    return payload


class RagIndex:
    """Thin wrapper around the local Qdrant client and the authoritative DB.

    ``client`` can be injected for tests.  Qdrant errors are converted to
    :class:`RagUnavailableError`; collection layout problems are typed
    collection errors.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        embedder: Embedder | None = None,
        client: Any | None = None,
        collection: str | None = None,
        timeout: float = 5.0,
    ) -> None:
        self.settings = settings or get_settings()
        self.embedder = embedder or get_embedder(self.settings)
        self.collection = collection or self.settings.qdrant_collection
        if not self.collection:
            raise RagConfigError("qdrant_collection must not be empty")
        self.timeout = float(timeout)
        self._client = client
        self._ensured = False

    @classmethod
    def from_settings(cls, settings: Settings | None = None, **kwargs: Any) -> RagIndex:
        return cls(settings=settings, **kwargs)

    # -- low-level Qdrant access ----------------------------------------
    @property
    def client(self) -> Any:
        if self._client is None:
            try:
                self._client = QdrantClient(
                    url=self.settings.qdrant_url,
                    api_key=self.settings.qdrant_api_key or None,
                    timeout=self.timeout,
                )
            except Exception as exc:  # pragma: no cover - construction is local
                raise RagUnavailableError(
                    "Local Qdrant client could not be created",
                    details={"reason": type(exc).__name__},
                ) from exc
        return self._client

    def close(self) -> None:
        if self._client is not None and hasattr(self._client, "close"):
            with contextlib.suppress(Exception):  # pragma: no cover - best effort
                self._client.close()

    def _call(self, method: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return method(*args, **kwargs)
        except RagError:
            raise
        except Exception as exc:
            raise RagUnavailableError(
                "Local Qdrant service is unavailable",
                details={"collection": self.collection, "reason": type(exc).__name__},
            ) from exc

    def collection_exists(self) -> bool:
        return bool(self._call(self.client.collection_exists, self.collection))

    def _layout(self) -> tuple[int, str]:
        info = self._call(self.client.get_collection, self.collection)
        try:
            params = info.config.params.vectors
        except AttributeError as exc:  # pragma: no cover - defensive
            raise RagCollectionError("Qdrant collection has no vector configuration") from exc
        if isinstance(params, dict) or not hasattr(params, "size"):
            raise RagCollectionError(
                "Named or unsupported Qdrant vector layouts are not supported"
            )
        size = int(params.size)
        distance = getattr(params.distance, "value", params.distance)
        return size, str(distance).lower()

    def _create_collection(self) -> None:
        self._call(
            self.client.create_collection,
            self.collection,
            vectors_config=qmodels.VectorParams(
                size=int(self.embedder.dim), distance=qmodels.Distance.COSINE
            ),
        )

    def ensure_collection(self, *, recreate: bool = False) -> dict[str, Any]:
        """Create the collection if needed and verify vector size/distance.

        A mismatching existing collection raises
        :class:`RagCollectionMismatchError` unless ``recreate=True`` is passed
        explicitly (which deletes the whole collection first).
        """

        if recreate:
            self._ensured = False
            if self.collection_exists():
                self._call(self.client.delete_collection, self.collection)
            self._create_collection()
            self._ensured = True
            return {
                "collection": self.collection,
                "created": True,
                "dim": int(self.embedder.dim),
                "distance": VECTOR_DISTANCE,
            }
        if self._ensured:
            return {
                "collection": self.collection,
                "created": False,
                "dim": int(self.embedder.dim),
                "distance": VECTOR_DISTANCE,
            }
        if not self.collection_exists():
            self._create_collection()
            self._ensured = True
            return {
                "collection": self.collection,
                "created": True,
                "dim": int(self.embedder.dim),
                "distance": VECTOR_DISTANCE,
            }
        size, distance = self._layout()
        if size != int(self.embedder.dim):
            raise RagCollectionMismatchError(
                "Existing Qdrant collection vector size does not match the embedder",
                details={
                    "collection": self.collection,
                    "existing_dim": size,
                    "embedder_dim": int(self.embedder.dim),
                },
            )
        if distance != VECTOR_DISTANCE:
            raise RagCollectionMismatchError(
                "Existing Qdrant collection distance is not cosine",
                details={"collection": self.collection, "existing_distance": distance},
            )
        self._ensured = True
        return {
            "collection": self.collection,
            "created": False,
            "dim": size,
            "distance": distance,
        }

    def _ensure_ready(self) -> None:
        if not self._ensured:
            self.ensure_collection()

    # -- scrolling / deletion helpers -----------------------------------
    def _workspace_filter(
        self,
        workspace_id: str,
        *,
        kind: str | None = None,
        entity_id: str | None = None,
    ) -> qmodels.Filter:
        must: list[Any] = [
            qmodels.FieldCondition(key="workspace_id", match=qmodels.MatchValue(value=workspace_id))
        ]
        if kind is not None:
            must.append(qmodels.FieldCondition(key="kind", match=qmodels.MatchValue(value=kind)))
        if entity_id is not None:
            must.append(qmodels.FieldCondition(key="entity_id", match=qmodels.MatchValue(value=entity_id)))
        return qmodels.Filter(must=must)

    def _scroll(
        self,
        workspace_id: str,
        *,
        kind: str | None = None,
        entity_id: str | None = None,
        with_payload: bool = True,
    ) -> list[Any]:
        scroll_filter = self._workspace_filter(workspace_id, kind=kind, entity_id=entity_id)
        records: list[Any] = []
        offset: Any = None
        seen_offsets: set[str] = set()
        while True:
            batch, next_offset = self._call(
                self.client.scroll,
                self.collection,
                scroll_filter=scroll_filter,
                limit=_SCROLL_BATCH,
                offset=offset,
                with_payload=with_payload,
                with_vectors=False,
            )
            records.extend(batch)
            if next_offset is None:
                break
            marker = str(next_offset)
            if marker in seen_offsets:  # pragma: no cover - defensive against a buggy client
                break
            seen_offsets.add(marker)
            offset = next_offset
        return records

    def _delete_ids(self, ids: Sequence[Any]) -> int:
        if not ids:
            return 0
        for batch in _chunks(list(ids), _UPSERT_BATCH):
            self._call(
                self.client.delete,
                self.collection,
                points_selector=qmodels.PointIdsList(points=[str(item) for item in batch]),
                wait=True,
            )
        return len(ids)

    def _point_ids_for(
        self, workspace_id: str, *, kind: str | None = None, entity_id: str | None = None
    ) -> list[str]:
        records = self._scroll(workspace_id, kind=kind, entity_id=entity_id, with_payload=False)
        return [str(record.id) for record in records]

    def _metadata_filter(
        self,
        workspace_id: str,
        *,
        kind: str | None = None,
        metadata: dict[str, Any] | None = None,
        point_ids: Sequence[str] | None = None,
    ) -> qmodels.Filter:
        """Build a workspace-scoped Qdrant filter with optional metadata.

        ``metadata`` supports exact matching on the payload's keyword fields
        (``category``, ``date``, ``document_id``, ``external_tx_id``,
        ``source``, ``currency``, ``entity_id``).  Month/merchant filters are
        applied on the retrieved payloads because the index stores full ISO
        dates and merchant text, not separate fields.
        """

        must: list[Any] = [
            qmodels.FieldCondition(key="workspace_id", match=qmodels.MatchValue(value=workspace_id))
        ]
        if kind is not None:
            must.append(qmodels.FieldCondition(key="kind", match=qmodels.MatchValue(value=kind)))
        allowed = {
            "category",
            "date",
            "document_id",
            "external_tx_id",
            "source",
            "currency",
            "entity_id",
        }
        for key, value in (metadata or {}).items():
            if key not in allowed or value in (None, ""):
                continue
            must.append(
                qmodels.FieldCondition(key=key, match=qmodels.MatchValue(value=value))
            )
        if point_ids is not None:
            ids = [str(item) for item in point_ids]
            if not ids:
                return qmodels.Filter(must=[qmodels.HasIdCondition(has_id=["__none__"])])
            must.append(qmodels.HasIdCondition(has_id=ids))
        return qmodels.Filter(must=must)

    def search_points(
        self,
        query_vector: Sequence[float] | np.ndarray,
        *,
        workspace_id: str,
        top_k: int = 10,
        kind: str | None = None,
        offset: int | None = None,
        metadata: dict[str, Any] | None = None,
        point_ids: Sequence[str] | None = None,
    ) -> list[Any]:
        """Low-level Qdrant similarity query scoped to one workspace.

        Returns raw scored points (payload included).  A missing collection
        yields an empty list; Qdrant failures raise ``RagUnavailableError``.
        Optional ``metadata`` filters exact payload fields and ``point_ids``
        restricts the similarity search to a known candidate set.
        """

        if kind is not None and kind not in KINDS:
            raise RagValidationError(f"Unknown RAG kind: {kind!r}")
        if not self.collection_exists():
            return []
        query_filter = self._metadata_filter(
            workspace_id, kind=kind, metadata=metadata, point_ids=point_ids
        )
        kwargs: dict[str, Any] = {
            "query": [float(value) for value in np.asarray(query_vector, dtype=np.float32).tolist()],
            "query_filter": query_filter,
            "limit": int(top_k),
            "with_payload": True,
            "with_vectors": False,
        }
        if offset is not None:
            kwargs["offset"] = int(offset)
        response = self._call(self.client.query_points, self.collection, **kwargs)
        return list(getattr(response, "points", []) or [])

    # -- embedding / point creation -------------------------------------
    def _embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, int(self.embedder.dim)), dtype=np.float32)
        try:
            batch_size = max(1, int(getattr(self.settings, "rag_embedding_batch_size", 16) or 16))
        except (TypeError, ValueError):  # pragma: no cover - defensive config guard
            batch_size = 16
        try:
            batch = getattr(self.embedder, "embed_batch", None)
            if callable(batch):
                rows = [batch(list(chunk)) for chunk in _chunks(list(texts), batch_size)]
                vectors = np.vstack([np.asarray(row, dtype=np.float32) for row in rows])
            else:  # pragma: no cover - third-party/custom embedder without batch API
                vectors = np.vstack([self.embedder.embed(text) for text in texts])
        except RagError:
            raise
        except Exception as exc:
            raise RagUnavailableError(
                "Local embedding provider failed",
                details={"provider": getattr(self.embedder, "provider", None), "reason": type(exc).__name__},
            ) from exc
        array = np.asarray(vectors, dtype=np.float32)
        if array.ndim == 1 and len(texts) == 1:
            array = array.reshape(1, -1)
        if array.ndim != 2 or array.shape[0] != len(texts) or array.shape[1] != int(self.embedder.dim):
            raise RagConfigError(
                "Embedding provider returned an unexpected shape",
                details={
                    "expected": [len(texts), int(self.embedder.dim)],
                    "actual": list(array.shape),
                },
            )
        return array

    def _make_points(self, specs: Sequence[tuple[str, dict[str, Any]]]) -> list[qmodels.PointStruct]:
        if not specs:
            return []
        vectors = self._embed_texts([payload["text_masked"] for _, payload in specs])
        points: list[qmodels.PointStruct] = []
        for row, (pid, payload) in enumerate(specs):
            points.append(
                qmodels.PointStruct(id=pid, vector=vectors[row].tolist(), payload=payload)
            )
        return points

    def _upsert(self, points: Sequence[qmodels.PointStruct]) -> int:
        for batch in _chunks(list(points), _UPSERT_BATCH):
            self._call(self.client.upsert, self.collection, points=list(batch), wait=True)
        return len(points)

    def _prune_entity(self, workspace_id: str, kind: str, entity_id: str, keep_ids: set[str]) -> int:
        existing = set(self._point_ids_for(workspace_id, kind=kind, entity_id=entity_id))
        stale = sorted(existing - keep_ids)
        return self._delete_ids(stale)

    # -- upserts ---------------------------------------------------------
    def _document_for(self, session: Session | None, transaction: Any) -> Document | None:
        if session is None:
            return None
        document_id = getattr(transaction, "document_id", None)
        if not document_id:
            return None
        document = session.get(Document, document_id)
        if document is not None and document.workspace_id != getattr(transaction, "workspace_id", None):
            return None
        return document

    @staticmethod
    def _attached_session(obj: Any) -> Session | None:
        """Return the session of an attached ORM object, if any."""

        state = getattr(obj, "_sa_instance_state", None)
        candidate = getattr(state, "session", None) if state is not None else None
        return candidate if isinstance(candidate, Session) else None

    def upsert_transaction(
        self,
        transaction: Any = None,
        maybe_transaction: Any = None,
        *,
        session: Session | None = None,
        page: int | None = None,
    ) -> dict[str, Any]:
        """Upsert one committed transaction and prune older points of that entity.

        Accepts ``upsert_transaction(tx, session=session)`` or
        ``upsert_transaction(session, tx)``.  Non-committed transactions are
        removed from the index instead of being embedded.
        """

        if isinstance(transaction, Session):
            session, transaction = transaction, maybe_transaction
        elif isinstance(maybe_transaction, Session):
            session = maybe_transaction
        if transaction is None:
            raise RagValidationError("A transaction is required")
        if isinstance(transaction, str) and session is not None:
            transaction = session.get(Transaction, transaction)
            if transaction is None:
                raise RagValidationError("Transaction was not found")
        if session is None:
            session = self._attached_session(transaction)
        if getattr(transaction, "status", "committed") != "committed":
            deleted = self.delete_entity(
                transaction.workspace_id, "transaction", transaction.id
            )
            return {"action": "deleted", "kind": "transaction", "entity_id": transaction.id, "deleted": deleted}
        document = self._document_for(session, transaction)
        payload = transaction_payload(transaction, document=document, settings=self.settings, page=page)
        pid = point_id(
            payload["workspace_id"], "transaction", payload["entity_id"], payload["revision"], 0
        )
        self._ensure_ready()
        points = self._make_points([(pid, payload)])
        self._upsert(points)
        pruned = self._prune_entity(
            payload["workspace_id"], "transaction", payload["entity_id"], {pid}
        )
        return {
            "action": "upserted",
            "kind": "transaction",
            "entity_id": payload["entity_id"],
            "point_id": pid,
            "revision": payload["revision"],
            "pruned": pruned,
            "payload": payload,
        }

    def upsert_transactions(
        self,
        transactions: Iterable[Any] = (),
        maybe_transactions: Any = None,
        *,
        session: Session | None = None,
    ) -> list[dict[str, Any]]:
        """Upsert several transactions (``(txs, session=...)`` or `(session, txs)``)."""

        if isinstance(transactions, Session):
            session, transactions = transactions, maybe_transactions or []
        elif isinstance(maybe_transactions, Session):
            session = maybe_transactions
        return [self.upsert_transaction(tx, session=session) for tx in transactions]

    def _document_chunks_from_db(self, session: Session, document: Document) -> list[DocumentChunk]:
        rows = session.execute(
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id == document.id,
                DocumentChunk.workspace_id == document.workspace_id,
            )
            .order_by(DocumentChunk.chunk_index)
        ).scalars()
        return list(rows)

    def upsert_document_chunks(
        self,
        *args: Any,
        document: Any | None = None,
        chunks: Iterable[Any] | None = None,
        session: Session | None = None,
    ) -> dict[str, Any]:
        """Upsert document chunks and prune stale points for the document.

        Flexible call forms (for convenience across ingestion/tests):
        ``upsert_document_chunks(chunks, document=doc)``,
        ``upsert_document_chunks(doc, chunks)``,
        ``upsert_document_chunks(chunks, session=session)``, or
        ``upsert_document_chunks(document, session=session)``.  A document row
        without chunks removes any previously indexed points for that document.
        """

        for item in args:
            if isinstance(item, Session):
                session = item
            elif isinstance(item, Document):
                document = item
            elif hasattr(item, "chunk_index") and hasattr(item, "text_masked"):
                existing = list(chunks) if chunks is not None else []
                existing.append(item)
                chunks = existing
            elif isinstance(item, str) and session is not None:
                maybe_document = session.get(Document, item)
                if maybe_document is None:
                    raise RagValidationError("Document was not found")
                document = maybe_document
            else:
                chunks = item
        if chunks is not None:
            if hasattr(chunks, "chunk_index"):
                chunks = [chunks]
            chunks = list(chunks)
            for chunk in chunks:
                if not (hasattr(chunk, "chunk_index") and hasattr(chunk, "text_masked")):
                    raise RagValidationError("chunks must be DocumentChunk-like rows")
        if session is None and document is not None:
            session = self._attached_session(document)
        if session is None and chunks:
            session = self._attached_session(chunks[0])
        if document is None and chunks:
            if session is None:
                raise RagValidationError("document or session is required to index document chunks")
            document_id = getattr(chunks[0], "document_id", None)
            document = session.get(Document, document_id) if document_id else None
        if document is not None and chunks is None:
            if session is None:
                raise RagValidationError("session is required to load chunks for this document")
            chunks = self._document_chunks_from_db(session, document)
        if document is None:
            raise RagValidationError("document or session is required to index document chunks")
        chunks = list(chunks or [])
        for chunk in chunks:
            if getattr(chunk, "document_id", document.id) != document.id:
                raise RagValidationError("chunk does not belong to the document")
            if getattr(chunk, "workspace_id", document.workspace_id) != document.workspace_id:
                raise RagValidationError("chunk workspace does not match document workspace")
        if not chunks:
            deleted = self.delete_entity(document.workspace_id, "document", document.id)
            return {
                "action": "deleted",
                "kind": "document",
                "entity_id": document.id,
                "chunks": 0,
                "pruned": deleted,
                "revision": int(getattr(document, "revision", 1) or 1),
            }
        specs: list[tuple[str, dict[str, Any]]] = []
        for chunk in sorted(chunks, key=lambda row: int(getattr(row, "chunk_index", 0) or 0)):
            payload = document_chunk_payload(chunk, document, settings=self.settings)
            pid = point_id(
                document.workspace_id,
                "document",
                document.id,
                payload["revision"],
                payload["chunk_index"],
            )
            specs.append((pid, payload))
        self._ensure_ready()
        points = self._make_points(specs)
        self._upsert(points)
        pruned = self._prune_entity(
            document.workspace_id, "document", document.id, {pid for pid, _ in specs}
        )
        return {
            "action": "upserted",
            "kind": "document",
            "entity_id": document.id,
            "chunks": len(points),
            "point_ids": [pid for pid, _ in specs],
            "revision": int(getattr(document, "revision", 1) or 1),
            "pruned": pruned,
        }

    def delete_entity(
        self, workspace_id: str, kind: str, entity_id: str, *, wait: bool = True
    ) -> int:
        """Delete all points of one entity (all revisions/chunks)."""

        if kind not in KINDS:
            raise RagValidationError(f"Unknown RAG kind: {kind!r}")
        if not self.collection_exists():
            return 0
        ids = self._point_ids_for(workspace_id, kind=kind, entity_id=entity_id)
        if not ids:
            return 0
        if wait:
            return self._delete_ids(ids)
        selector = self._workspace_filter(workspace_id, kind=kind, entity_id=entity_id)
        self._call(
            self.client.delete,
            self.collection,
            points_selector=qmodels.FilterSelector(filter=selector),
            wait=False,
        )
        return len(ids)

    # -- retrieval convenience (delegates to pvcfo.rag.retrieval) --------
    def search(
        self,
        query: str,
        *,
        workspace_id: str,
        top_k: int | None = None,
        kind: str | None = None,
    ) -> list[dict[str, Any]]:
        """Delegate to :func:`pvcfo.rag.retrieval.search` using this index."""

        from pvcfo.rag.retrieval import search

        return search(
            query,
            workspace_id=workspace_id,
            top_k=top_k,
            kind=kind,
            settings=self.settings,
            index=self,
        )

    def search_with_lexical_boost(
        self,
        query: str,
        *,
        workspace_id: str,
        top_k: int | None = None,
        kind: str | None = None,
        lexical_weight: float = 0.25,
    ) -> list[dict[str, Any]]:
        from pvcfo.rag.retrieval import search_with_lexical_boost

        return search_with_lexical_boost(
            query,
            workspace_id=workspace_id,
            top_k=top_k,
            kind=kind,
            settings=self.settings,
            index=self,
            lexical_weight=lexical_weight,
        )

    # -- authoritative row indexing -------------------------------------
    def index_transaction(
        self, session: Session, transaction_id: Any, *, workspace_id: str | None = None
    ) -> dict[str, Any]:
        if isinstance(transaction_id, Transaction):
            transaction = transaction_id
            transaction_id = transaction.id
        else:
            transaction = session.get(Transaction, transaction_id)
        if transaction is None:
            deleted = 0
            if workspace_id:
                deleted = self.delete_entity(workspace_id, "transaction", transaction_id)
            return {
                "action": "deleted",
                "kind": "transaction",
                "entity_id": transaction_id,
                "reason": "transaction_missing",
                "deleted": deleted,
            }
        if workspace_id and transaction.workspace_id != workspace_id:
            # The event belongs to another workspace; never cross-index it.
            deleted = self.delete_entity(workspace_id, "transaction", transaction_id)
            return {
                "action": "deleted",
                "kind": "transaction",
                "entity_id": transaction_id,
                "reason": "workspace_mismatch",
                "deleted": deleted,
            }
        return self.upsert_transaction(transaction, session=session)

    def index_document(
        self, session: Session, document_id: Any, *, workspace_id: str | None = None
    ) -> dict[str, Any]:
        if isinstance(document_id, Document):
            document = document_id
            document_id = document.id
        else:
            document = session.get(Document, document_id)
        if document is None:
            deleted = 0
            if workspace_id:
                deleted = self.delete_entity(workspace_id, "document", document_id)
            return {
                "action": "deleted",
                "kind": "document",
                "entity_id": document_id,
                "reason": "document_missing",
                "deleted": deleted,
            }
        if workspace_id and document.workspace_id != workspace_id:
            deleted = self.delete_entity(workspace_id, "document", document_id)
            return {
                "action": "deleted",
                "kind": "document",
                "entity_id": document_id,
                "reason": "workspace_mismatch",
                "deleted": deleted,
            }
        chunks = self._document_chunks_from_db(session, document)
        result = self.upsert_document_chunks(chunks, document=document)
        result["document_id"] = document.id
        return result

    # -- rebuild / verify ------------------------------------------------
    def _authoritative_payloads(
        self, session: Session, workspace_id: str
    ) -> tuple[list[tuple[str, dict[str, Any]]], dict[str, int]]:
        """Return the expected (point_id, payload) specs from authoritative rows."""

        documents = {
            doc.id: doc
            for doc in session.execute(
                select(Document).where(Document.workspace_id == workspace_id)
            ).scalars()
        }
        transactions = list(
            session.execute(
                select(Transaction)
                .where(
                    Transaction.workspace_id == workspace_id,
                    Transaction.status == "committed",
                )
                .order_by(Transaction.id)
            ).scalars()
        )
        chunk_rows = list(
            session.execute(
                select(DocumentChunk)
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(
                    DocumentChunk.workspace_id == workspace_id,
                    Document.workspace_id == workspace_id,
                )
                .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
            ).scalars()
        )
        specs: list[tuple[str, dict[str, Any]]] = []
        for transaction in transactions:
            document = documents.get(getattr(transaction, "document_id", None))
            payload = transaction_payload(transaction, document=document, settings=self.settings)
            pid = point_id(
                workspace_id, "transaction", payload["entity_id"], payload["revision"], 0
            )
            specs.append((pid, payload))
        for chunk in chunk_rows:
            document = documents.get(chunk.document_id)
            if document is None:  # pragma: no cover - join already guarantees this
                continue
            payload = document_chunk_payload(chunk, document, settings=self.settings)
            pid = point_id(
                workspace_id, "document", document.id, payload["revision"], payload["chunk_index"]
            )
            specs.append((pid, payload))
        stats = {
            "transactions": len(transactions),
            "documents": len(
                {payload["document_id"] for _, payload in specs if payload["kind"] == "document"}
            ),
            "chunks": len(chunk_rows),
        }
        return specs, stats

    def rebuild_index(
        self,
        session: Session,
        workspace_id: str,
        *,
        recreate_collection: bool = False,
        recreate: bool | None = None,
        verify: bool = True,
    ) -> dict[str, Any]:
        """Rebuild the workspace index from authoritative rows and verify it.

        All committed transactions and all document chunks of the workspace are
        upserted; points not present in the authoritative set (old revisions,
        deleted transactions/documents/chunks) are removed.  The resulting
        stored manifest is compared with the expected manifest; a mismatch
        raises :class:`RagIndexVerificationError`.
        """

        if recreate is not None:
            recreate_collection = bool(recreate)
        self.ensure_collection(recreate=recreate_collection)
        specs, stats = self._authoritative_payloads(session, workspace_id)
        points = self._make_points(specs)
        expected_ids = {str(point.id) for point in points}
        existing_ids = set(self._point_ids_for(workspace_id))
        stale_ids = sorted(existing_ids - expected_ids)
        deleted = self._delete_ids(stale_ids)
        upserted = self._upsert(points)
        expected_manifest = build_manifest(points)
        stored = self._scroll(workspace_id, with_payload=True)
        actual_manifest = build_manifest(stored)
        verified = expected_manifest == actual_manifest
        if verify and not verified:
            raise RagIndexVerificationError(
                "Qdrant index manifest does not match authoritative rows after rebuild",
                details={
                    "workspace_id": workspace_id,
                    "expected": expected_manifest,
                    "actual": actual_manifest,
                },
            )
        return {
            "collection": self.collection,
            "workspace_id": workspace_id,
            "point_count": len(points),
            "upserted": upserted,
            "deleted": deleted,
            "transactions": stats["transactions"],
            "chunks": stats["chunks"],
            "manifest": actual_manifest,
            "expected_manifest": expected_manifest,
            "verified": verified,
            "embedding": {
                "provider": getattr(self.embedder, "provider", None),
                "model": getattr(self.embedder, "model", None),
                "dim": getattr(self.embedder, "dim", None),
            },
        }

    def verify_index(self, session: Session, workspace_id: str) -> dict[str, Any]:
        """Compare the stored workspace points with authoritative rows (no writes)."""

        specs, _ = self._authoritative_payloads(session, workspace_id)
        expected_points = self._make_points(specs)
        expected_manifest = build_manifest(expected_points)
        if self.collection_exists():
            stored = self._scroll(workspace_id, with_payload=True)
        else:
            stored = []
        actual_manifest = build_manifest(stored)
        return {
            "collection": self.collection,
            "workspace_id": workspace_id,
            "verified": expected_manifest == actual_manifest,
            "manifest": actual_manifest,
            "expected_manifest": expected_manifest,
        }


# ---------------------------------------------------------------------------
# Convenience module-level functions (used by API/worker/tests).
# ---------------------------------------------------------------------------

def ensure_collection(
    *, settings: Settings | None = None, recreate: bool = False, index: RagIndex | None = None
) -> dict[str, Any]:
    return (index or RagIndex(settings=settings)).ensure_collection(recreate=recreate)


def rebuild_index(
    session: Session,
    workspace_id: str,
    *,
    settings: Settings | None = None,
    index: RagIndex | None = None,
    recreate_collection: bool = False,
    recreate: bool | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    return (index or RagIndex(settings=settings)).rebuild_index(
        session,
        workspace_id,
        recreate_collection=recreate_collection,
        recreate=recreate,
        verify=verify,
    )


def verify_index(
    session: Session,
    workspace_id: str,
    *,
    settings: Settings | None = None,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    return (index or RagIndex(settings=settings)).verify_index(session, workspace_id)


def index_transaction(
    session: Session,
    transaction_id: str,
    *,
    settings: Settings | None = None,
    workspace_id: str | None = None,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    return (index or RagIndex(settings=settings)).index_transaction(
        session, transaction_id, workspace_id=workspace_id
    )


def index_document(
    session: Session,
    document_id: str,
    *,
    settings: Settings | None = None,
    workspace_id: str | None = None,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    return (index or RagIndex(settings=settings)).index_document(
        session, document_id, workspace_id=workspace_id
    )
