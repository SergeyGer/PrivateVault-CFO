"""Typed errors for the local RAG subsystem.

Retrieval, indexing and the outbox worker must fail in a predictable way: the
ledger and import pipeline treat RAG as a best-effort side channel.  All
failures therefore derive from :class:`RagError`; a missing/unreachable Qdrant
service is always reported as :class:`RagUnavailableError` so callers can
retry or degrade without inspecting third-party exceptions.
"""

from __future__ import annotations

from pvcfo.core.errors import PVCError


class RagError(PVCError):
    """Base class for expected RAG errors."""

    code = "RAG_ERROR"
    status_code = 500


class RagUnavailableError(RagError):
    """Qdrant (or a configured local embedding server) is not reachable."""

    code = "RAG_UNAVAILABLE"
    status_code = 503


class RagConfigError(RagError):
    """The configured embedding provider/model cannot be used."""

    code = "RAG_CONFIG_ERROR"
    status_code = 500


class RagCollectionError(RagError):
    """The Qdrant collection is missing an incompatible vector layout."""

    code = "RAG_COLLECTION_ERROR"
    status_code = 500


class RagCollectionMismatchError(RagCollectionError):
    """Existing collection vector size/distance differs from the embedder."""

    code = "RAG_COLLECTION_MISMATCH"
    status_code = 409


class RagIndexVerificationError(RagError):
    """The stored index does not match the authoritative rebuild manifest."""

    code = "RAG_INDEX_VERIFICATION_FAILED"
    status_code = 500


class RagValidationError(RagError):
    """Invalid retrieval/indexing argument (for example an unknown kind)."""

    code = "RAG_VALIDATION_ERROR"
    status_code = 422
