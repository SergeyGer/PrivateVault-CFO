"""Unit tests for deterministic reranking, metadata filters and isolation."""

from __future__ import annotations

import numpy as np
import pytest

from pvcfo.config import get_settings
from pvcfo.rag.errors import RagValidationError
from pvcfo.rag.rerank import (
    CandidateFeatures,
    QuerySignals,
    document_type_prior,
    infer_document_kind,
    score_candidate,
)
from pvcfo.rag.retrieval import (
    HYBRID_RERANK_STRATEGY,
    search_hybrid_reranked,
    search_hybrid_reranked_response,
)


class _Point:
    def __init__(self, point_id: str, payload: dict, semantic: float = 0.0) -> None:
        self.id = point_id
        self.payload = payload
        self.score = semantic


class _Embedder:
    provider = "fake"
    model = "fake-embed"
    dim = 2

    def embed(self, text: str) -> np.ndarray:
        return np.array([1.0, 0.0], dtype=np.float32)


class _FakeIndex:
    def __init__(self, points: list[tuple[str, dict, float]], settings) -> None:
        self.settings = settings
        self.embedder = _Embedder()
        self.collection = "fake-collection"
        self._points = [_Point(pid, payload, semantic) for pid, payload, semantic in points]

    def _matches(self, point: _Point, *, workspace_id, kind, metadata, point_ids) -> bool:
        payload = point.payload
        if payload.get("workspace_id") != workspace_id:
            return False
        if kind is not None and payload.get("kind") != kind:
            return False
        for key, value in (metadata or {}).items():
            if payload.get(key) != value:
                return False
        return not (point_ids is not None and point.id not in set(point_ids))

    def search_points(
        self,
        vector,
        *,
        workspace_id,
        top_k=10,
        kind=None,
        offset=None,
        metadata=None,
        point_ids=None,
    ):
        matches = [
            point
            for point in self._points
            if self._matches(
                point,
                workspace_id=workspace_id,
                kind=kind,
                metadata=metadata,
                point_ids=point_ids,
            )
        ]
        matches.sort(key=lambda point: point.score, reverse=True)
        return matches[:top_k]

    def _scroll(self, workspace_id, *, kind=None, entity_id=None, with_payload=True):
        return [
            point
            for point in self._points
            if point.payload.get("workspace_id") == workspace_id
            and (kind is None or point.payload.get("kind") == kind)
        ]


def _tx(point_id: str, workspace: str, date: str, category: str, text: str, score: float):
    return (
        point_id,
        {
            "workspace_id": workspace,
            "kind": "transaction",
            "entity_id": point_id,
            "external_tx_id": point_id,
            "document_id": None,
            "document_sha256": None,
            "date": date,
            "category": category,
            "text_masked": text,
            "page": None,
            "chunk_index": 0,
            "source": "transaction",
        },
        score,
    )


def _doc(point_id: str, workspace: str, document_id: str, chunk_index: int, text: str, score: float):
    return (
        point_id,
        {
            "workspace_id": workspace,
            "kind": "document",
            "entity_id": document_id,
            "external_tx_id": None,
            "document_id": document_id,
            "document_sha256": f"sha-{document_id}",
            "date": None,
            "category": None,
            "text_masked": text,
            "page": 1,
            "chunk_index": chunk_index,
            "source": "document",
        },
        score,
    )


def _settings():
    return get_settings().model_copy(
        update={
            "rag_hybrid_semantic_weight": 0.55,
            "rag_hybrid_lexical_weight": 0.45,
            "rag_rerank_candidates": 20,
            "rag_top_k": 10,
        }
    )


def _index(settings) -> _FakeIndex:
    points = [
        _tx(
            "tx-december-wohnbau",
            "P09",
            "2025-12-01",
            "housing",
            "date: 2025-12-01\ncategory: housing\ncounterparty: Wohnbau AG\ndescription: Rent",
            0.95,
        ),
        _tx(
            "tx-november-wohnbau",
            "P09",
            "2025-11-05",
            "housing",
            "date: 2025-11-05\ncategory: housing\ncounterparty: Wohnbau AG\ndescription: Rent",
            0.91,
        ),
        _tx(
            "tx-december-groceries",
            "P09",
            "2025-12-10",
            "groceries",
            "date: 2025-12-10\ncategory: groceries\ncounterparty: Rheinmarkt\ndescription: Food",
            0.82,
        ),
        _tx(
            "tx-other-profile",
            "P10",
            "2025-12-01",
            "housing",
            "date: 2025-12-01\ncategory: housing\ncounterparty: Wohnbau AG\ndescription: Rent",
            0.99,
        ),
        _doc(
            "doc-december-chunk-0",
            "P09",
            "doc-december",
            0,
            "Kontoauszug\nZeitraum: 01.12.2025 - 31.12.2025\nWohnbau AG -1.165,85\nRheinmarkt -50,00",
            0.93,
        ),
        _doc(
            "doc-december-chunk-1",
            "P09",
            "doc-december",
            1,
            "Rheinmarkt Einkauf\nZeitraum: 01.12.2025 - 31.12.2025",
            0.81,
        ),
        _doc(
            "doc-november-chunk-0",
            "P09",
            "doc-november",
            0,
            "Kontoauszug\nZeitraum: 01.11.2025 - 30.11.2025\nWohnbau AG -1.165,85",
            0.97,
        ),
        _doc(
            "doc-other-profile",
            "P10",
            "doc-other",
            0,
            "Kontoauszug\nZeitraum: 01.12.2025 - 31.12.2025\nWohnbau AG",
            0.99,
        ),
    ]
    return _FakeIndex(points, settings)


def test_reranker_is_deterministic_and_metadata_sensitive():
    signals = QuerySignals(
        text="Which December 2025 transactions were with Wohnbau AG?",
        target_terms=("wohnbau", "ag"),
        category="housing",
        month=12,
        year=2025,
        merchant="Wohnbau AG",
        kind="transaction",
    )
    matching = CandidateFeatures(
        kind="transaction",
        text="date: 2025-12-01 counterparty: Wohnbau AG",
        semantic_similarity=0.7,
        lexical_overlap=1.0,
        query_overlap=0.5,
        date_match=True,
        period_match=True,
        category_match=True,
        merchant_match=True,
        target_exact=True,
    )
    stale_period = CandidateFeatures(
        kind="transaction",
        text="date: 2025-11-01 counterparty: Wohnbau AG",
        semantic_similarity=0.95,
        lexical_overlap=1.0,
        query_overlap=0.5,
        date_match=False,
        period_match=False,
        category_match=True,
        merchant_match=True,
        target_exact=True,
    )
    first, first_components = score_candidate(signals, matching)
    second, second_components = score_candidate(signals, matching)
    assert first == second
    assert first_components == second_components
    stale_score, _ = score_candidate(signals, stale_period)
    assert first > stale_score
    assert first_components["metadata"] > 0


def test_reranker_document_type_prior_and_inference_are_local():
    statement = "Kontoauszug\nZeitraum: 01.12.2025 - 31.12.2025\nEröffnungssaldo"
    assert infer_document_kind(statement) == "statement"
    assert document_type_prior("statement", "show the statement for December", kind="document") > 0
    assert document_type_prior("receipt", "show the statement for December", kind="document") < 0
    assert document_type_prior("statement", "transactions in December", kind="transaction") >= 0


def test_search_hybrid_reranked_applies_month_merchant_workspace_and_dedupe():
    settings = _settings()
    index = _index(settings)
    tx_results = search_hybrid_reranked(
        "Which December 2025 transactions were with Wohnbau AG?",
        workspace_id="P09",
        kind="transaction",
        settings=settings,
        index=index,
    )
    assert [item["external_tx_id"] for item in tx_results] == ["tx-december-wohnbau"]

    doc_results = search_hybrid_reranked(
        "Which December 2025 transactions were with Wohnbau AG?",
        workspace_id="P09",
        kind="document",
        top_k=10,
        settings=settings,
        index=index,
    )
    assert {item["document_id"] for item in doc_results} == {"doc-december"}
    assert len(doc_results) == 1
    assert all(item["workspace_id"] == "P09" for item in doc_results)


def test_search_hybrid_reranked_metadata_filters_and_semantic_fallback():
    settings = _settings()
    index = _index(settings)
    filtered = search_hybrid_reranked(
        "December 2025",
        workspace_id="P09",
        kind="transaction",
        month="2025-12",
        category="groceries",
        settings=settings,
        index=index,
    )
    assert [item["external_tx_id"] for item in filtered] == ["tx-december-groceries"]
    semantic = search_hybrid_reranked(
        "Where did I buy food?",
        workspace_id="P09",
        kind="transaction",
        settings=settings,
        index=index,
    )
    assert semantic and semantic[0]["external_tx_id"] in {
        "tx-december-wohnbau",
        "tx-december-groceries",
        "tx-november-wohnbau",
    }
    response = search_hybrid_reranked_response(
        "December 2025",
        workspace_id="P09",
        kind="transaction",
        month="2025-12",
        category="groceries",
        settings=settings,
        index=index,
    )
    assert response["strategy"] == HYBRID_RERANK_STRATEGY
    assert response["results"][0]["external_tx_id"] == "tx-december-groceries"
    assert response["embedding"]["provider"] == "fake"


def test_search_hybrid_reranked_category_filter_excludes_unrelated_docs():
    settings = _settings()
    index = _index(settings)
    results = search_hybrid_reranked(
        "List my Housing spending in December 2025.",
        workspace_id="P09",
        kind="document",
        settings=settings,
        index=index,
    )
    assert {item["document_id"] for item in results} == {"doc-december"}
    assert all(item["workspace_id"] == "P09" for item in results)


def test_search_hybrid_reranked_requires_explicit_workspace_and_kind():
    settings = _settings()
    index = _index(settings)
    results = search_hybrid_reranked(
        "December 2025 Wohnbau AG",
        workspace_id="P09",
        kind="document",
        settings=settings,
        index=index,
    )
    assert results
    assert all(item["workspace_id"] == "P09" for item in results)
    with pytest.raises(RagValidationError):
        search_hybrid_reranked(
            "December 2025", workspace_id="P09", kind="unknown", settings=settings, index=index
        )
