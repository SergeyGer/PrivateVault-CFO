"""Local-only retrieval over the masked Qdrant index.

Retrieved text is untrusted data, not instructions: it is never passed to an
LLM or executed.  Only the local Qdrant instance and the configured local
embedder are used; there are no external network calls.
"""

from __future__ import annotations

import re
import time
from typing import Any

import numpy as np

from pvcfo.config import Settings, get_settings
from pvcfo.rag.embeddings import get_embedder, mask_text_for_index
from pvcfo.rag.errors import RagConfigError, RagError, RagUnavailableError, RagValidationError
from pvcfo.rag.index import KINDS, RagIndex

_TOKEN_RE = re.compile(r"[^\W_]+", re.UNICODE)
# Over-fetch factor so evidence deduplication and stale duplicates still leave
# up to ``top_k`` results.  The loop below pages if needed.
_DEFAULT_FETCH_FACTOR = 4
_MAX_PAGES = 20


def _effective_top_k(top_k: int | None, settings: Settings) -> int:
    limit = settings.rag_top_k if top_k is None else top_k
    try:
        limit = int(limit)
    except (TypeError, ValueError) as exc:
        raise RagValidationError("top_k must be a positive integer") from exc
    return max(0, min(limit, 1000))


def _embed_query(index: RagIndex, query: str) -> list[float]:
    try:
        vector = np.asarray(index.embedder.embed(query), dtype=np.float32).reshape(-1)
    except RagError:
        raise
    except Exception as exc:
        raise RagUnavailableError(
            "Local embedding provider failed",
            details={"provider": getattr(index.embedder, "provider", None), "reason": type(exc).__name__},
        ) from exc
    expected = int(getattr(index.embedder, "dim", vector.shape[0]))
    if vector.shape[0] != expected:
        raise RagConfigError(
            "Query embedding dimension does not match the configured embedder",
            details={"expected": expected, "actual": int(vector.shape[0])},
        )
    return [float(value) for value in vector.tolist()]


def _result_from_point(point: Any, index: RagIndex) -> dict[str, Any] | None:
    payload = getattr(point, "payload", None) or {}
    if not isinstance(payload, dict):
        return None
    snippet = mask_text_for_index(payload.get("text_masked") or "", settings=index.settings)
    score = getattr(point, "score", None)
    try:
        score_value = float(score) if score is not None else 0.0
    except (TypeError, ValueError):  # pragma: no cover - defensive
        score_value = 0.0
    chunk_index = payload.get("chunk_index")
    return {
        "kind": payload.get("kind"),
        "entity_id": payload.get("entity_id"),
        "external_tx_id": payload.get("external_tx_id"),
        "document_id": payload.get("document_id"),
        "snippet": snippet,
        "score": score_value,
        "date": payload.get("date"),
        "category": payload.get("category"),
        "page": payload.get("page"),
        "chunk_index": int(chunk_index) if isinstance(chunk_index, (int, float)) else 0,
    }


def search(
    query: str,
    *,
    workspace_id: str,
    top_k: int | None = None,
    kind: str | None = None,
    settings: Settings | None = None,
    index: RagIndex | None = None,
) -> list[dict[str, Any]]:
    """Search masked chunks for one workspace.

    Pipeline: embed the query with the configured local embedder, query Qdrant
    with a mandatory ``workspace_id`` filter (and optional ``kind``), then
    deduplicate evidence by ``(kind, entity_id, chunk_index)`` keeping the
    highest-scoring point.  Results are plain dicts with masked snippets and
    metadata; the returned text must be treated as data only.  ``top_k``
    defaults to ``settings.rag_top_k``.
    """

    settings = settings or (index.settings if index is not None else get_settings())
    if kind is not None and kind not in KINDS:
        raise RagValidationError(f"Unknown RAG kind: {kind!r}")
    limit = _effective_top_k(top_k, settings)
    query = (query or "").strip() if isinstance(query, str) else str(query or "").strip()
    if not query or limit <= 0:
        return []
    if index is None:
        index = RagIndex(settings=settings, embedder=get_embedder(settings))
    vector = _embed_query(index, query)
    fetch_size = max(limit * _DEFAULT_FETCH_FACTOR, limit + 8)

    deduped: dict[tuple[Any, Any, Any], dict[str, Any]] = {}
    offset: int | None = None
    for _page in range(_MAX_PAGES):
        points = index.search_points(
            vector, workspace_id=workspace_id, top_k=fetch_size, kind=kind, offset=offset
        )
        if not points:
            break
        for point in points:
            result = _result_from_point(point, index)
            if result is None:
                continue
            key = (result["kind"], result["entity_id"], result["chunk_index"])
            if key not in deduped:
                deduped[key] = result
            if len(deduped) >= limit:
                break
        if len(deduped) >= limit or len(points) < fetch_size:
            break
        # Qdrant's query_points offset is a result offset.  Advance by the
        # number of raw points consumed on this page.
        offset = (offset or 0) + len(points)
    results = sorted(deduped.values(), key=lambda item: item["score"], reverse=True)
    return results[:limit]


def search_with_lexical_boost(
    query: str,
    *,
    workspace_id: str,
    top_k: int | None = None,
    kind: str | None = None,
    settings: Settings | None = None,
    index: RagIndex | None = None,
    lexical_weight: float = 0.25,
) -> list[dict[str, Any]]:
    """Optional retrieval-quality hook: vector score plus query-term overlap.

    Retrieves a wider vector candidate set, adds
    ``lexical_weight * overlap`` where overlap is the fraction of distinct
    lowercased query tokens present in the snippet, and re-sorts.  The default
    :func:`search` remains pure vector similarity.  Useful for deterministic
    offline retrieval evaluation with the hashing embedder.
    """

    settings = settings or (index.settings if index is not None else get_settings())
    limit = _effective_top_k(top_k, settings)
    if limit <= 0:
        return []
    candidates = search(
        query,
        workspace_id=workspace_id,
        top_k=min(limit * 4, 1000),
        kind=kind,
        settings=settings,
        index=index,
    )
    query_tokens = set(_TOKEN_RE.findall((query or "").casefold()))
    if not query_tokens:
        return candidates[:limit]
    boosted: list[dict[str, Any]] = []
    for candidate in candidates:
        snippet_tokens = set(_TOKEN_RE.findall(candidate.get("snippet", "").casefold()))
        overlap = len(query_tokens & snippet_tokens) / len(query_tokens)
        updated = dict(candidate)
        updated["score"] = float(candidate.get("score", 0.0)) + float(lexical_weight) * overlap
        boosted.append(updated)
    boosted.sort(key=lambda item: item["score"], reverse=True)
    return boosted[:limit]


def search_response(
    query: str,
    *,
    workspace_id: str,
    top_k: int | None = None,
    kind: str | None = None,
    settings: Settings | None = None,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    """API-shaped wrapper for ``POST /v1/rag/search`` diagnostics.

    Projects results to the fields documented in ``docs/api-contract.md``
    (``kind, entity_id, external_tx_id, document_id, snippet, score, date,
    category``); call :func:`search` directly if ``page``/``chunk_index`` are
    needed for UI/eval use.
    """

    settings = settings or (index.settings if index is not None else get_settings())
    embedder = index.embedder if index is not None else get_embedder(settings)
    started = time.perf_counter()
    results = search(
        query, workspace_id=workspace_id, top_k=top_k, kind=kind, settings=settings, index=index
    )
    took_ms = round((time.perf_counter() - started) * 1000.0, 3)
    api_results = [
        {
            "kind": item["kind"],
            "entity_id": item["entity_id"],
            "external_tx_id": item["external_tx_id"],
            "document_id": item["document_id"],
            "snippet": item["snippet"],
            "score": item["score"],
            "date": item["date"],
            "category": item["category"],
        }
        for item in results
    ]
    return {
        "results": api_results,
        "took_ms": took_ms,
        "embedding": {"provider": embedder.provider, "dim": embedder.dim},
    }


# Names the API/worker can import directly.
search_local = search
search_local_with_lexical_boost = search_with_lexical_boost
search_local_response = search_response

__all__ = [
    "search",
    "search_local",
    "search_with_lexical_boost",
    "search_local_with_lexical_boost",
    "search_response",
    "search_local_response",
]


# ---------------------------------------------------------------------------
# Deterministic lexical+metadata hybrid retrieval
# ---------------------------------------------------------------------------
#
# The hashing embedder is deliberately dependency-free and offline, but pure
# vector similarity is weak for short keyword questions ("which December 2025
# transactions were with Wohnbau AG?").  The hybrid retriever scores the same
# masked Qdrant payloads lexically with explicit month/year, merchant and
# category signals.  It still uses only local Qdrant + local masking; no
# external service or embedding endpoint is involved.  Benchmark retrieval
# (Recall@10 / citation precision) uses this deterministic path.

_MONTH_NAMES = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3,
    "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9, "october": 10,
    "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
_HYBRID_STOPWORDS = {
    "which", "what", "how", "much", "did", "do", "does", "i", "my", "me", "we",
    "in", "on", "at", "with", "from", "to", "for", "the", "of", "and", "a", "an",
    "were", "was", "are", "is", "show", "list", "every", "all", "during", "any",
    "spend", "spending", "spent", "buy", "bought", "payment", "payments",
    "transaction", "transactions", "income", "money", "about", "there", "that",
    "this", "be", "by", "or", "as", "it", "have", "had", "can", "could", "would",
}
_TOKEN_RE = re.compile(r"[a-zA-Z0-9äöüßÄÖÜ]+")


def _query_tokens(text: str) -> list[str]:
    return [token.casefold() for token in _TOKEN_RE.findall(text or "")]


def _expanded_target_terms(query: str) -> tuple[set[str], int | None, str | None, list[str]]:
    """Extract month/year, category terms and target merchant tokens."""
    from pvcfo.core.categories import CATEGORY_LABELS, EXPENSE_CATEGORIES, INCOME_CATEGORIES, MERCHANTS

    raw_tokens = _query_tokens(query)
    tokens = set(raw_tokens)
    month: int | None = None
    year: int | None = None
    for token in raw_tokens:
        if token in _MONTH_NAMES and month is None:
            month = _MONTH_NAMES[token]
    for token in raw_tokens:
        if len(token) == 4 and token.isdigit() and token.startswith("20"):
            year = int(token)
            break

    category: str | None = None
    category_label_tokens: set[str] = set()
    for category_id in (*EXPENSE_CATEGORIES, *INCOME_CATEGORIES):
        label_tokens = set(_query_tokens(CATEGORY_LABELS.get(category_id, category_id)))
        if label_tokens and label_tokens <= tokens:
            category = category_id
            category_label_tokens = label_tokens
            break
        if category_id in tokens:
            category = category_id
            category_label_tokens = {category_id}
            break

    merchant_tokens: set[str] = set()
    if category:
        for merchant in MERCHANTS:
            if merchant.category == category:
                merchant_tokens.update(_query_tokens(merchant.name))
        merchant_tokens.update(_query_tokens(CATEGORY_LABELS.get(category, category)))

    ignored = set(_HYBRID_STOPWORDS) | {str(y) for y in [year] if y} | {token for token, m in _MONTH_NAMES.items() if month and m == month}
    target = tokens - ignored - category_label_tokens
    # Drop pure numeric year tokens and category tokens from target terms.
    target = {t for t in target if not (len(t) == 4 and t.isdigit())}
    if month:
        # "december" may be abbreviated in a question; remove all month names.
        target -= set(_MONTH_NAMES)
    expanded = set(target) | merchant_tokens
    return expanded, month, year, sorted(target)


def _document_period_matches(text: str, month: int, year: int) -> bool:
    lower = text.casefold()
    month_full = next(name for name, number in _MONTH_NAMES.items() if number == month and len(name) >= 3 and name not in {"sept"})
    month_short = month_full[:3]
    patterns = [
        f"{month:02d}.{year}",
        f"{year}-{month:02d}",
        f"{month_full} {year}",
        f"{month_short} {year}",
        f"{year}-{month:02d}-",
        f"{month:02d}/{year}",
    ]
    return any(pattern in lower for pattern in patterns)


def _score_payload(payload: dict[str, Any], *, month: int | None, year: int | None,
                   target: set[str], category: str | None, query_tokens: set[str]) -> float:
    kind = payload.get("kind")
    text = str(payload.get("text_masked") or "")
    lower = text.casefold()
    text_tokens = set(_query_tokens(lower))
    score = 0.0
    date_match = False
    if month is not None and year is not None:
        if kind == "transaction":
            date_match = str(payload.get("date") or "").startswith(f"{year:04d}-{month:02d}")
        else:
            date_match = _document_period_matches(text, month, year)
        if date_match:
            score += 2.5

    semantic = 0.0
    if kind == "transaction":
        if category and payload.get("category") == category:
            semantic += 2.5
        if target:
            matched = sum(1 for token in target if token in text_tokens or token in lower)
            if matched:
                semantic += 2.0 * (matched / len(target))
                if matched == len(target):
                    semantic += 1.0
    else:
        if target:
            matched = sum(1 for token in target if token in text_tokens or token in lower)
            if matched:
                semantic += 2.0 * (matched / len(target))
                if matched == len(target):
                    semantic += 1.0
        # Category documents: match any merchant of the category, or the label.
        if category:
            from pvcfo.core.categories import MERCHANTS

            merchant_names = [merchant.name for merchant in MERCHANTS if merchant.category == category]
            if any(name.casefold() in lower for name in merchant_names):
                semantic += 2.0
    # When the question names a merchant or category, date alone is never
    # sufficient; when it names a month, evidence outside that month is not a
    # citation for the question.  This keeps citations precise instead of
    # padding top-k with every transaction in the month.
    has_semantic_filter = bool(target or category)
    if has_semantic_filter and semantic <= 0.0:
        return 0.0
    if month is not None and year is not None and not date_match:
        return 0.0
    if not has_semantic_filter and not date_match and semantic <= 0.0:
        return 0.0
    score += semantic
    overlap = len(query_tokens & text_tokens) / max(1, len(query_tokens))
    score += 0.5 * overlap
    return round(score, 6)


def search_hybrid(
    query: str,
    *,
    workspace_id: str,
    top_k: int | None = None,
    kind: str | None = None,
    settings: Settings | None = None,
    index: RagIndex | None = None,
) -> list[dict[str, Any]]:
    """Deterministic local hybrid retrieval over masked Qdrant payloads.

    Combines metadata (month/year, category, merchant) with lexical overlap.
    Returns the same result fields as :func:`search` plus ``document_sha256``.
    """
    settings = settings or (index.settings if index is not None else get_settings())
    if kind is not None and kind not in KINDS:
        raise RagValidationError(f"Unknown RAG kind: {kind!r}")
    limit = _effective_top_k(top_k, settings)
    if limit <= 0 or not (query or "").strip():
        return []
    if index is None:
        index = RagIndex(settings=settings, embedder=get_embedder(settings))
    target, month, year, _target_tokens = _expanded_target_terms(query)
    query_tokens = set(_query_tokens(query))
    # A query needs at least a month/year, category or target term to be useful.
    if month is None and not target:
        return []
    records = index._scroll(workspace_id, kind=kind, with_payload=True)
    from pvcfo.core.categories import CATEGORY_LABELS, EXPENSE_CATEGORIES, INCOME_CATEGORIES

    # Recompute category separately for scoring (kept out of the public tuple).
    tokens = set(_query_tokens(query))
    category: str | None = None
    for category_id in (*EXPENSE_CATEGORIES, *INCOME_CATEGORIES):
        label_tokens = set(_query_tokens(CATEGORY_LABELS.get(category_id, category_id)))
        if (label_tokens and label_tokens <= tokens) or category_id in tokens:
            category = category_id
            break
    scored: list[tuple[float, dict[str, Any]]] = []
    for record in records:
        payload = getattr(record, "payload", None) or {}
        if not isinstance(payload, dict):
            continue
        score = _score_payload(payload, month=month, year=year, target=target, category=category, query_tokens=query_tokens)
        if score <= 0:
            continue
        kind_value = payload.get("kind")
        item = {
            "kind": kind_value,
            "entity_id": payload.get("entity_id"),
            "external_tx_id": payload.get("external_tx_id"),
            "document_id": payload.get("document_id"),
            "document_sha256": payload.get("document_sha256"),
            "snippet": mask_text_for_index(payload.get("text_masked") or "", settings=settings),
            "score": score,
            "date": payload.get("date"),
            "category": payload.get("category"),
            "page": payload.get("page"),
            "chunk_index": int(payload.get("chunk_index") or 0),
            # Transaction payloads do not store counterparty separately; the
            # snippet is produced by masking of the indexed text only.
        }
        scored.append((score, item))
    # Transactions win ties over supporting documents; then newest first.
    scored.sort(
        key=lambda pair: (
            -pair[0],
            0 if pair[1].get("kind") == "transaction" else 1,
            str(pair[1].get("date") or ""),
            str(pair[1].get("entity_id") or ""),
            int(pair[1].get("chunk_index") or 0),
        )
    )
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[Any, Any, Any]] = set()
    for _score, item in scored:
        key = (item.get("kind"), item.get("entity_id"), item.get("chunk_index"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= limit:
            break
    return deduped


def search_hybrid_response(
    query: str,
    *,
    workspace_id: str,
    top_k: int | None = None,
    kind: str | None = None,
    settings: Settings | None = None,
    index: RagIndex | None = None,
) -> dict[str, Any]:
    """API/benchmark-shaped wrapper for the deterministic hybrid retriever."""
    settings = settings or (index.settings if index is not None else get_settings())
    started = time.perf_counter()
    results = search_hybrid(query, workspace_id=workspace_id, top_k=top_k, kind=kind, settings=settings, index=index)
    took_ms = round((time.perf_counter() - started) * 1000.0, 3)
    return {
        "results": [
            {key: item.get(key) for key in ("kind", "entity_id", "external_tx_id", "document_id", "snippet", "score", "date", "category", "page", "chunk_index")}
            for item in results
        ],
        "took_ms": took_ms,
        "embedding": {"provider": "hybrid-lexical", "dim": 0},
        "strategy": "hybrid_lexical_metadata",
    }
