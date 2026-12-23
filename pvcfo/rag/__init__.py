"""Local RAG: embeddings, Qdrant indexing, retrieval and classification.

Public entry points used by the API and the worker:

* ``search`` / ``search_local`` / ``search_response`` – local retrieval.
* ``process_outbox`` / ``process_pending_outbox`` / ``process_pending_events``
  – process ``OutboxEvent`` rows; safe to call from a worker loop.
* ``rebuild_index`` / ``rebuild_index_for_workspace`` – authoritative rebuild
  with count/content-hash manifest verification.
* ``classify_transaction`` / ``classify_rows`` – deterministic rules with an
  optional local Ollama classifier.
"""

from __future__ import annotations

from pvcfo.rag.classify import (
    Classification,
    OllamaClient,
    classify_rows,
    classify_transaction,
)
from pvcfo.rag.embeddings import (
    Embedder,
    FastEmbedEmbedder,
    HashingEmbedder,
    OllamaEmbedder,
    embedding_info,
    get_embedder,
    local_mask_text,
    mask_for_rag,
    mask_text_for_index,
)
from pvcfo.rag.errors import (
    RagCollectionError,
    RagCollectionMismatchError,
    RagConfigError,
    RagError,
    RagIndexVerificationError,
    RagUnavailableError,
    RagValidationError,
)
from pvcfo.rag.index import (
    PAYLOAD_KEYS,
    RagIndex,
    build_manifest,
    document_chunk_payload,
    ensure_collection,
    index_document,
    index_transaction,
    payload_hash,
    point_id,
    rebuild_index,
    transaction_index_text,
    transaction_payload,
    verify_index,
)
from pvcfo.rag.outbox import (
    OUTBOX_BACKOFF_BASE_SECONDS,
    OUTBOX_BACKOFF_MAX_SECONDS,
    process_outbox,
    process_pending_events,
    process_pending_outbox,
    rebuild_index_for_workspace,
)
from pvcfo.rag.rerank import (
    CandidateFeatures,
    QuerySignals,
    document_type_prior,
    infer_document_kind,
    score_candidate,
)
from pvcfo.rag.retrieval import (
    HYBRID_RERANK_STRATEGY,
    search,
    search_hybrid,
    search_hybrid_reranked,
    search_hybrid_reranked_response,
    search_hybrid_response,
    search_local,
    search_local_response,
    search_local_with_lexical_boost,
    search_response,
    search_with_lexical_boost,
)

__all__ = [
    # embeddings / masking
    "Embedder",
    "HashingEmbedder",
    "OllamaEmbedder",
    "FastEmbedEmbedder",
    "get_embedder",
    "embedding_info",
    "mask_text_for_index",
    "mask_for_rag",
    "local_mask_text",
    # errors
    "RagError",
    "RagUnavailableError",
    "RagConfigError",
    "RagCollectionError",
    "RagCollectionMismatchError",
    "RagIndexVerificationError",
    "RagValidationError",
    # index
    "RagIndex",
    "PAYLOAD_KEYS",
    "point_id",
    "payload_hash",
    "build_manifest",
    "transaction_index_text",
    "transaction_payload",
    "document_chunk_payload",
    "ensure_collection",
    "rebuild_index",
    "verify_index",
    "index_transaction",
    "index_document",
    # outbox
    "process_outbox",
    "process_pending_outbox",
    "process_pending_events",
    "rebuild_index_for_workspace",
    "OUTBOX_BACKOFF_BASE_SECONDS",
    "OUTBOX_BACKOFF_MAX_SECONDS",
    # retrieval
    "search",
    "search_local",
    "search_response",
    "search_local_response",
    "search_with_lexical_boost",
    "search_local_with_lexical_boost",
    "search_hybrid",
    "search_hybrid_response",
    "search_hybrid_reranked",
    "search_hybrid_reranked_response",
    "HYBRID_RERANK_STRATEGY",
    # reranking
    "CandidateFeatures",
    "QuerySignals",
    "document_type_prior",
    "infer_document_kind",
    "score_candidate",
    # classification
    "Classification",
    "OllamaClient",
    "classify_transaction",
    "classify_rows",
]
