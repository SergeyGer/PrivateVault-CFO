"""Deterministic local reranking for hybrid RAG retrieval.

The reranker is intentionally model-free and deterministic: it combines the
semantic similarity reported by the local embedding space with lexical and
metadata evidence extracted from the masked Qdrant payload.  It never calls an
external service and never reads raw text; all inputs are masked snippets and
metadata already stored in the index.

The measured hybrid score is a weighted sum of:

* semantic similarity (from the local embedder, e.g. ``bge-m3``),
* lexical target/query overlap (exact merchant, category and period tokens),
* metadata agreement (month/period, category, kind, profile/workspace), and
* a document-type prior (statement vs receipt vs CSV vs generic document).

The weights come from ``rag_hybrid_semantic_weight`` and
``rag_hybrid_lexical_weight`` so evaluation runs can freeze them in settings.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_TOKEN_RE = re.compile(r"[0-9A-Za-zÄÖÜäöüß]+", re.UNICODE)

# Query phrases that indicate the user wants a particular evidence type.
_DOCUMENT_HINTS: dict[str, tuple[str, ...]] = {
    "statement": ("statement", "bank statement", "kontoauszug", "auszug", "relevé"),
    "receipt": ("receipt", "beleg", "quittung", "rechnung", "invoice", "justificatif"),
    "csv": ("csv", "export"),
    "document": ("document", "dokument", "pdf", "file", "datei", "unterlagen"),
}

# Markers used to infer the type of an indexed document chunk.  These are
# conservative; a chunk with no marker is a generic document.
_DOCUMENT_TYPE_MARKERS: dict[str, tuple[str, ...]] = {
    "statement": ("kontoauszug", "bank statement", "zeitraum:", "eröffnungssaldo", "schlusssaldo"),
    "receipt": ("quittung", "receipt", "beleg", "rechnung", "ust", "vat"),
    "csv": ("buchungstag", "booking date", "transaction date", "csv"),
}


def tokenise(text: str) -> list[str]:
    return [token.casefold() for token in _TOKEN_RE.findall(text or "")]


def infer_document_kind(text: str) -> str | None:
    """Infer a coarse document type from masked chunk text."""

    lowered = (text or "").casefold()
    for kind, markers in _DOCUMENT_TYPE_MARKERS.items():
        if any(marker in lowered for marker in markers):
            return kind
    return None


def query_document_hint(query: str) -> str | None:
    lowered = (query or "").casefold()
    for kind, hints in _DOCUMENT_HINTS.items():
        if any(hint in lowered for hint in hints):
            return kind
    return None


def document_type_prior(
    document_kind: str | None, query: str, *, kind: str | None = None
) -> float:
    """Bounded prior in ``[-0.10, 0.10]`` for citation selection.

    A transaction query slightly prefers transactions; a document query never
    penalises documents.  When the query explicitly names a document type
    (statement, receipt, ...), matching chunks receive a small bonus.  These
    values are deliberately small: metadata/period filters remain the hard
    constraints and semantic similarity remains the main ranking signal.
    """

    hint = query_document_hint(query)
    if kind == "transaction":
        base = 0.05
    elif kind == "document":
        base = 0.0
    else:
        base = 0.0
    if hint and document_kind:
        if hint == document_kind:
            base += 0.10
        elif hint == "document":
            base += 0.05
        else:
            base -= 0.05
    return round(max(-0.10, min(0.10, base)), 6)


@dataclass(frozen=True)
class QuerySignals:
    """Structured query signals used by the deterministic reranker."""

    text: str = ""
    target_terms: tuple[str, ...] = ()
    category: str | None = None
    month: int | None = None
    year: int | None = None
    merchant: str | None = None
    kind: str | None = None


@dataclass(frozen=True)
class CandidateFeatures:
    """Reranker inputs extracted from a masked Qdrant candidate."""

    kind: str | None
    text: str = ""
    semantic_similarity: float = 0.0
    lexical_overlap: float = 0.0
    query_overlap: float = 0.0
    date_match: bool = False
    period_match: bool = False
    category_match: bool = False
    merchant_match: bool = False
    target_exact: bool = False
    source: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


def score_candidate(
    signals: QuerySignals,
    features: CandidateFeatures,
    *,
    semantic_weight: float = 0.55,
    lexical_weight: float = 0.45,
    use_rerank: bool = True,
) -> tuple[float, dict[str, float]]:
    """Return ``(score, components)`` for one candidate.

    ``score`` is the value returned to callers as the result ``score``.  The
    components are kept for diagnostics and unit tests; they are plain floats
    so they can be logged safely.
    """

    semantic_weight = max(0.0, float(semantic_weight))
    lexical_weight = max(0.0, float(lexical_weight))
    similarity = max(-1.0, min(1.0, float(features.semantic_similarity)))
    semantic = (similarity + 1.0) / 2.0
    lexical_overlap = max(0.0, min(1.0, float(features.lexical_overlap)))
    query_overlap = max(0.0, min(1.0, float(features.query_overlap)))

    lexical_component = lexical_weight * (0.75 * lexical_overlap + 0.25 * query_overlap)
    semantic_component = semantic_weight * semantic

    metadata = 0.0
    if signals.month is not None and signals.year is not None:
        if features.period_match:
            metadata += 0.30
        elif features.date_match:
            metadata += 0.25
        else:
            metadata -= 0.20
    if signals.category:
        if features.category_match:
            metadata += 0.20
        else:
            metadata -= 0.05
    if signals.merchant:
        if features.merchant_match:
            metadata += 0.25
        else:
            metadata -= 0.05
    if features.target_exact:
        metadata += 0.15
    if signals.target_terms and lexical_overlap <= 0.0:
        metadata -= 0.05

    kind_prior = document_type_prior(
        infer_document_kind(features.text), signals.text, kind=features.kind or signals.kind
    )
    # A kind-filtered query should prefer the requested kind if both are mixed.
    if signals.kind and features.kind and features.kind == signals.kind:
        kind_prior += 0.05
    if not use_rerank:
        # `rag_rerank_enabled=false` keeps the semantic+lexical fusion but
        # disables metadata/document-type rerank bonuses.
        metadata = 0.0
        kind_prior = 0.0

    score = semantic_component + lexical_component + metadata + kind_prior
    components = {
        "semantic": round(semantic_component, 6),
        "lexical": round(lexical_component, 6),
        "metadata": round(metadata, 6),
        "document_type_prior": round(kind_prior, 6),
    }
    return round(score, 6), components


__all__ = [
    "CandidateFeatures",
    "QuerySignals",
    "document_type_prior",
    "infer_document_kind",
    "query_document_hint",
    "score_candidate",
    "tokenise",
]
