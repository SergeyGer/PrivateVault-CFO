"""Local-only retrieval over the masked Qdrant index.

Retrieved text is untrusted data, not instructions: it is never passed to an
LLM or executed.  Only the local Qdrant instance and the configured local
embedder are used; there are no external network calls.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from typing import Any

import numpy as np

from pvcfo.config import Settings, get_settings
from pvcfo.rag.embeddings import get_embedder, mask_text_for_index
from pvcfo.rag.errors import RagConfigError, RagError, RagUnavailableError, RagValidationError
from pvcfo.rag.index import KINDS, RagIndex
from pvcfo.rag.rerank import (
    CandidateFeatures,
    QuerySignals,
    score_candidate,
)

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
    # German, French, Spanish, Italian and Dutch month names/abbreviations.
    # bge-m3 is multilingual; metadata extraction must not silently drop a
    # month because the question is not in English.
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "mai": 5, "juni": 6,
    "juli": 7, "oktober": 10, "dezember": 12, "dez": 12,
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10,
    "novembre": 11, "décembre": 12, "decembre": 12,
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11,
    "diciembre": 12,
    "gennaio": 1, "febbraio": 2, "aprile": 4, "maggio": 5, "giugno": 6,
    "luglio": 7, "settembre": 9, "ottobre": 10, "dicembre": 12,
    "januari": 1, "februari": 2, "maart": 3, "mei": 5, "augustus": 8,
}
_MONTH_ALIASES: dict[int, tuple[str, ...]] = {
    number: tuple(name for name, value in _MONTH_NAMES.items() if value == number and len(name) >= 3)
    for number in range(1, 13)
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
    patterns = [
        f"{month:02d}.{year}",
        f"{year}-{month:02d}",
        f"{year}-{month:02d}-",
        f"{month:02d}/{year}",
        f"{month:02d}/{year:04d}",
        f"{year}{month:02d}",
    ]
    for alias in _MONTH_ALIASES.get(month, ()):
        patterns.append(f"{alias} {year}")
        patterns.append(f"{alias} {year:04d}")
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


# ---------------------------------------------------------------------------
# Semantic + lexical hybrid retrieval with deterministic local reranking
# ---------------------------------------------------------------------------
#
# This is the production-quality path for a real local embedding model (for
# example ``bge-m3``): the query is embedded locally, the vector index supplies
# semantic candidates, the deterministic metadata/lexical index supplies
# constrained candidates (month, category, merchant), and the reranker fuses
# both signals.  The older ``search_hybrid`` function above is intentionally
# left unchanged for backwards compatibility and as an evaluation baseline.

HYBRID_RERANK_STRATEGY = "hybrid_semantic_lexical_reranked"


def _canonical_category(value: str | None) -> str | None:
    """Resolve a category id or human label; return ``None`` when unknown."""

    if not value:
        return None
    from pvcfo.core.categories import ALL_CATEGORIES, CATEGORY_LABELS

    raw = str(value).strip().casefold()
    if raw in ALL_CATEGORIES:
        return raw
    normalized = raw.replace("-", "_").replace(" ", "_")
    if normalized in ALL_CATEGORIES:
        return normalized
    for category_id, label in CATEGORY_LABELS.items():
        if raw == label.casefold() or normalized == label.casefold().replace(" ", "_"):
            return category_id
    return None


def _detect_query_category(query: str) -> str | None:
    from pvcfo.core.categories import ALL_CATEGORIES, CATEGORY_LABELS

    tokens = set(_query_tokens(query))
    for category_id in ALL_CATEGORIES:
        label_tokens = set(_query_tokens(CATEGORY_LABELS.get(category_id, category_id)))
        if label_tokens and label_tokens <= tokens:
            return category_id
        if category_id in tokens:
            return category_id
    return None


def _detect_query_merchant(query: str) -> str | None:
    """Return the full canonical merchant name when the query names one."""

    from pvcfo.core.categories import MERCHANTS

    lowered = (query or "").casefold()
    for merchant in MERCHANTS:
        name = merchant.name.casefold()
        if name and name in lowered:
            return merchant.name
    return None


def _parse_month_parameter(value: str | int | None) -> tuple[int | None, int | None]:
    if value is None or value == "":
        return None, None
    if isinstance(value, int):
        if 1 <= value <= 12:
            return value, None
        raise RagValidationError("month filter must be 1..12 or 'YYYY-MM'")
    text = str(value).strip()
    match = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", text)
    if match:
        year, month = int(match.group(1)), int(match.group(2))
        if not 1 <= month <= 12:
            raise RagValidationError("month filter is out of range")
        return month, year
    match = re.fullmatch(r"(\d{1,2})[-/.](\d{4})", text)
    if match:
        month, year = int(match.group(1)), int(match.group(2))
        if not 1 <= month <= 12:
            raise RagValidationError("month filter is out of range")
        return month, year
    raise RagValidationError("month filter must be 'YYYY-MM' (for example 2025-12)")


def _payload_matches_month(payload: dict[str, Any], month: int, year: int) -> bool:
    kind = payload.get("kind")
    if kind == "transaction":
        return str(payload.get("date") or "").startswith(f"{year:04d}-{month:02d}")
    return _document_period_matches(str(payload.get("text_masked") or ""), month, year)


def _category_matches_payload(payload: dict[str, Any], category: str | None) -> bool:
    if not category:
        return True
    if payload.get("kind") == "transaction":
        return payload.get("category") == category
    from pvcfo.core.categories import CATEGORY_LABELS, MERCHANTS

    lowered = str(payload.get("text_masked") or "").casefold()
    label = CATEGORY_LABELS.get(category, category).casefold()
    if label and label in lowered:
        return True
    return any(
        merchant.category == category and merchant.name.casefold() in lowered
        for merchant in MERCHANTS
    )


def _merchant_matches_payload(payload: dict[str, Any], merchant: str | None) -> bool:
    if not merchant:
        return True
    lowered = str(payload.get("text_masked") or "").casefold()
    return merchant.casefold() in lowered


def _candidate_features(
    payload: dict[str, Any],
    *,
    semantic_similarity: float,
    signals: QuerySignals,
    query_tokens: set[str],
    target_terms: set[str],
    merchant: str | None,
) -> CandidateFeatures:
    text = str(payload.get("text_masked") or "")
    lowered = text.casefold()
    text_tokens = set(_query_tokens(lowered))
    matched_target = sum(
        1 for token in target_terms if token in text_tokens or token in lowered
    )
    lexical_overlap = matched_target / len(target_terms) if target_terms else 0.0
    query_matched = sum(1 for token in query_tokens if token in text_tokens)
    query_overlap = query_matched / len(query_tokens) if query_tokens else 0.0
    month, year = signals.month, signals.year
    if month is not None and year is not None:
        period_match = _payload_matches_month(payload, month, year)
    else:
        period_match = False
    date_match = period_match
    if payload.get("kind") == "transaction" and month is not None and year is not None:
        date_match = str(payload.get("date") or "").startswith(f"{year:04d}-{month:02d}")
    if month is None or year is None:
        metadata_date = str(payload.get("date") or "")
        date_match = bool(metadata_date)
    category_match = _category_matches_payload(payload, signals.category)
    merchant_match = _merchant_matches_payload(payload, merchant)
    target_exact = bool(target_terms) and matched_target == len(target_terms)
    return CandidateFeatures(
        kind=payload.get("kind"),
        text=text,
        semantic_similarity=semantic_similarity,
        lexical_overlap=lexical_overlap,
        query_overlap=query_overlap,
        date_match=date_match,
        period_match=period_match,
        category_match=category_match,
        merchant_match=merchant_match,
        target_exact=target_exact,
        source=payload.get("source"),
        metadata=payload,
    )


def _point_payload(point: Any) -> dict[str, Any]:
    payload = getattr(point, "payload", None) or {}
    return payload if isinstance(payload, dict) else {}


def _point_score(point: Any) -> float:
    try:
        return float(getattr(point, "score", 0.0) or 0.0)
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return 0.0


def search_hybrid_reranked(
    query: str,
    *,
    workspace_id: str,
    top_k: int | None = None,
    kind: str | None = None,
    settings: Settings | None = None,
    index: RagIndex | None = None,
    month: str | int | None = None,
    category: str | None = None,
    merchant: str | None = None,
    query_vector: Sequence[float] | None = None,
) -> list[dict[str, Any]]:
    """Semantic + lexical hybrid retrieval with deterministic local reranking.

    Metadata filters are applied as hard constraints:

    * ``workspace_id`` (profile isolation) and ``kind`` are enforced by Qdrant,
    * ``month`` (``YYYY-MM`` or the month named in the query) filters
      transaction dates and document periods,
    * ``category`` filters transactions by their exact category and documents
      by category label/merchant text,
    * ``merchant`` matches the masked merchant phrase in the chunk text.

    The semantic candidate pool comes from the configured local embedder; the
    lexical candidate pool comes from the existing metadata/lexical scorer.  If
    the local embedding endpoint fails, retrieval degrades to the lexical pool
    instead of returning fabricated semantic results.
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

    expanded, query_month, query_year, target_tokens = _expanded_target_terms(query)
    parsed_month, parsed_year = _parse_month_parameter(month)
    if parsed_month is not None:
        query_month = parsed_month
        if parsed_year is not None:
            query_year = parsed_year
    resolved_category = None
    if category is not None:
        resolved_category = _canonical_category(category)
        if resolved_category is None:
            raise RagValidationError(f"Unknown category filter: {category!r}")
    else:
        resolved_category = _detect_query_category(query)
    resolved_merchant = merchant.strip() if isinstance(merchant, str) and merchant.strip() else _detect_query_merchant(query)

    target_terms = set(expanded) | set(target_tokens)
    if resolved_merchant:
        target_terms.update(_query_tokens(resolved_merchant))
    query_tokens = set(_query_tokens(query)) - set(_HYBRID_STOPWORDS)
    signals = QuerySignals(
        text=query,
        target_terms=tuple(sorted(target_terms)),
        category=resolved_category,
        month=query_month,
        year=query_year,
        merchant=resolved_merchant,
        kind=kind,
    )

    candidate_count = max(
        1, min(200, max(int(getattr(settings, "rag_rerank_candidates", 40) or 40), limit * 4))
    )
    candidates: dict[str, dict[str, Any]] = {}

    def add_candidate(point: Any, *, semantic: float | None = None, lexical: float | None = None) -> None:
        point_id = str(getattr(point, "id", "") or "")
        if not point_id:
            return
        payload = _point_payload(point)
        if not payload:
            return
        entry = candidates.setdefault(
            point_id,
            {"point_id": point_id, "payload": payload, "semantic": None, "lexical": 0.0},
        )
        if semantic is not None:
            entry["semantic"] = float(semantic)
        if lexical is not None:
            entry["lexical"] = max(float(entry.get("lexical") or 0.0), float(lexical))

    vector: list[float] | None = None
    if query_vector is not None:
        # Precomputed query vectors are an evaluation/runtime optimisation.  The
        # vector must come from the same frozen embedding space as the index;
        # callers own that consistency check.
        vector = [float(value) for value in np.asarray(query_vector, dtype=np.float32).reshape(-1)]
    else:
        try:
            vector = _embed_query(index, query)
        except RagUnavailableError:
            vector = None
    if vector is not None:
        metadata = {"category": resolved_category} if resolved_category and kind == "transaction" else None
        try:
            semantic_points = index.search_points(
                vector,
                workspace_id=workspace_id,
                top_k=candidate_count,
                kind=kind,
                metadata=metadata,
            )
        except RagUnavailableError:
            semantic_points = []
        for point in semantic_points:
            add_candidate(point, semantic=_point_score(point))

    # Lexical/metadata pool.  Only scan when the query has an explicit
    # month/category/merchant signal; pure semantic questions use vectors.
    if query_month is not None or target_terms or resolved_category or resolved_merchant:
        try:
            records = index._scroll(workspace_id, kind=kind, with_payload=True)
        except RagUnavailableError:
            records = []
        lexical_pool: list[tuple[float, Any]] = []
        for record in records:
            payload = _point_payload(record)
            if not payload:
                continue
            raw_score = _score_payload(
                payload,
                month=query_month,
                year=query_year,
                target=target_terms,
                category=resolved_category,
                query_tokens=query_tokens,
            )
            if raw_score > 0:
                lexical_pool.append((raw_score, record))
        lexical_pool.sort(key=lambda pair: (-pair[0], str(getattr(pair[1], "id", ""))))
        for raw_score, record in lexical_pool[: max(candidate_count * 2, 100)]:
            add_candidate(record, lexical=raw_score)

    # Obtain semantic scores for lexical candidates that were outside the
    # original vector top-N, using a local vector query restricted to the union
    # candidate ids.  This avoids re-embedding candidate text.
    if vector is not None:
        missing = [
            point_id
            for point_id, entry in candidates.items()
            if entry.get("semantic") is None
        ]
        if missing:
            try:
                scored = index.search_points(
                    vector,
                    workspace_id=workspace_id,
                    top_k=len(missing),
                    kind=kind,
                    point_ids=missing,
                )
            except RagUnavailableError:
                scored = []
            for point in scored:
                entry = candidates.get(str(getattr(point, "id", "") or ""))
                if entry is not None:
                    entry["semantic"] = _point_score(point)

    if not candidates:
        return []

    scored_items: list[dict[str, Any]] = []
    for entry in candidates.values():
        payload = entry["payload"]
        if payload.get("workspace_id") != workspace_id:
            continue
        if kind is not None and payload.get("kind") != kind:
            continue
        if query_month is not None and query_year is not None:
            if not _payload_matches_month(payload, query_month, query_year):
                continue
        if resolved_merchant and not _merchant_matches_payload(payload, resolved_merchant):
            continue
        # Category is a hard filter for all evidence kinds.  Transaction rows
        # carry the exact category; document chunks match a category label or
        # one of the category's merchants, which is how the benchmark labels
        # decide whether a statement/receipt cites that category.  This keeps
        # unrelated savings/credit statements out of a category citation set.
        if resolved_category and not _category_matches_payload(payload, resolved_category):
            continue
        semantic = entry.get("semantic")
        semantic_value = float(semantic) if semantic is not None else 0.0
        features = _candidate_features(
            payload,
            semantic_similarity=semantic_value,
            signals=signals,
            query_tokens=query_tokens,
            target_terms=target_terms,
            merchant=resolved_merchant,
        )
        score, components = score_candidate(
            signals,
            features,
            semantic_weight=float(getattr(settings, "rag_hybrid_semantic_weight", 0.55)),
            lexical_weight=float(getattr(settings, "rag_hybrid_lexical_weight", 0.45)),
            use_rerank=bool(getattr(settings, "rag_rerank_enabled", True)),
        )
        item = {
            "kind": payload.get("kind"),
            "entity_id": payload.get("entity_id"),
            "external_tx_id": payload.get("external_tx_id"),
            "document_id": payload.get("document_id"),
            "document_sha256": payload.get("document_sha256"),
            "workspace_id": payload.get("workspace_id"),
            "source": payload.get("source"),
            "snippet": mask_text_for_index(
                payload.get("text_masked") or "", settings=settings
            ),
            "score": score,
            "semantic_similarity": round(semantic_value, 6),
            "lexical_score": round(float(entry.get("lexical") or 0.0), 6),
            "rerank_components": components,
            "date": payload.get("date"),
            "category": payload.get("category"),
            "page": payload.get("page"),
            "chunk_index": int(payload.get("chunk_index") or 0),
        }
        scored_items.append(item)

    scored_items.sort(
        key=lambda item: (
            -float(item.get("score") or 0.0),
            0 if item.get("kind") == "transaction" else 1,
            str(item.get("date") or ""),
            str(item.get("entity_id") or ""),
            int(item.get("chunk_index") or 0),
        )
    )
    results: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    seen_documents: set[str] = set()
    for item in scored_items:
        if item.get("kind") == "document":
            doc_id = str(item.get("document_id") or "")
            key: tuple[Any, ...] = ("document", doc_id)
            if not doc_id or doc_id in seen_documents:
                continue
            seen_documents.add(doc_id)
        else:
            key = (
                item.get("kind"),
                item.get("entity_id"),
                item.get("chunk_index"),
            )
            if key in seen:
                continue
        seen.add(key)
        results.append(item)
        if len(results) >= limit:
            break
    return results


def summarize_rerank_diagnostics(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Small diagnostics helper used by the retrieval evaluation report."""

    if not results:
        return {"results": 0, "mean_score": None}
    return {
        "results": len(results),
        "mean_score": round(
            sum(float(item.get("score") or 0.0) for item in results) / len(results), 6
        ),
        "with_semantic": sum(
            1 for item in results if float(item.get("semantic_similarity") or 0.0) != 0.0
        ),
    }


def search_hybrid_reranked_response(
    query: str,
    *,
    workspace_id: str,
    top_k: int | None = None,
    kind: str | None = None,
    settings: Settings | None = None,
    index: RagIndex | None = None,
    month: str | int | None = None,
    category: str | None = None,
    merchant: str | None = None,
) -> dict[str, Any]:
    """API/benchmark-shaped wrapper for the reranked hybrid retriever."""

    settings = settings or (index.settings if index is not None else get_settings())
    embedder = index.embedder if index is not None else get_embedder(settings)
    started = time.perf_counter()
    results = search_hybrid_reranked(
        query,
        workspace_id=workspace_id,
        top_k=top_k,
        kind=kind,
        settings=settings,
        index=index,
        month=month,
        category=category,
        merchant=merchant,
    )
    took_ms = round((time.perf_counter() - started) * 1000.0, 3)
    return {
        "results": [
            {
                key: item.get(key)
                for key in (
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
                    "semantic_similarity",
                )
            }
            for item in results
        ],
        "took_ms": took_ms,
        "embedding": {
            "provider": getattr(embedder, "provider", None),
            "model": getattr(embedder, "model", None),
            "dim": getattr(embedder, "dim", None),
        },
        "strategy": HYBRID_RERANK_STRATEGY,
    }


__all__ = [
    "HYBRID_RERANK_STRATEGY",
    "search",
    "search_local",
    "search_with_lexical_boost",
    "search_local_with_lexical_boost",
    "search_response",
    "search_local_response",
    "search_hybrid",
    "search_hybrid_response",
    "search_hybrid_reranked",
    "search_hybrid_reranked_response",
    "summarize_rerank_diagnostics",
]
