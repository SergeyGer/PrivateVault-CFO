"""Isolation and strategy reporting tests for benchmark retrieval."""

from __future__ import annotations

from types import SimpleNamespace

from pvcfo.benchmark.corpus import (
    file_sha256,
    load_corpus,
    load_retrieval_query_set,
)
from pvcfo.benchmark.retrieval import (
    _cross_profile_violations,
    _profile_maps,
    evaluate_question_set,
)


def _corpus():
    return SimpleNamespace(
        transactions=[
            {"profile_id": "P09", "tx_key": "tx-P09-0001", "external_tx_id": "ext-P09-1"},
            {"profile_id": "P10", "tx_key": "tx-P10-0001", "external_tx_id": "ext-P10-1"},
        ],
        documents=[
            {"profile_id": "P09", "sha256": "sha-p09"},
            {"profile_id": "P10", "sha256": "sha-p10"},
        ],
    )


def test_cross_profile_violations_detect_workspace_and_entity_leaks():
    tx_map, doc_map = _profile_maps(_corpus())
    own_results = [
        {
            "workspace_id": "P09",
            "kind": "transaction",
            "external_tx_id": "ext-P09-1",
            "document_sha256": None,
        },
        {"workspace_id": "P09", "kind": "document", "document_sha256": "sha-p09"},
    ]
    assert (
        _cross_profile_violations(
            own_results,
            workspace_id="P09",
            tx_profile=tx_map,
            doc_profile=doc_map,
        )
        == []
    )
    leaked = [
        {
            "workspace_id": "P10",
            "kind": "transaction",
            "external_tx_id": "ext-P10-1",
            "document_sha256": None,
        },
        {
            "workspace_id": "P09",
            "kind": "document",
            "document_sha256": "sha-p10",
        },
    ]
    violations = _cross_profile_violations(
        leaked,
        workspace_id="P09",
        tx_profile=tx_map,
        doc_profile=doc_map,
    )
    reasons = {item["reason"] for item in violations}
    assert "workspace_mismatch" in reasons
    assert "transaction_from_other_profile" in reasons
    assert "document_from_other_profile" in reasons
    assert len(violations) >= 3


def test_extended_query_set_is_frozen_and_preserves_base(settings):
    corpus = load_corpus(settings)
    query_set = load_retrieval_query_set(settings)
    assert query_set["query_set_version"] == "retrieval_queries_v2"
    assert len(query_set["queries"]) == 180
    assert query_set["counts"]["by_answerable"] == {
        "answerable": 171,
        "unanswerable": 9,
    }
    assert query_set["counts"]["by_question_type"]["scanned_statement"] == 5
    assert query_set["counts"]["by_question_type"]["receipt"] == 14
    assert query_set["questions_sha256"] == file_sha256(query_set["questions_path"])
    assert query_set["manifest_sha256"] == file_sha256(query_set["manifest_path"])
    by_id = {row["qid"]: row for row in query_set["queries"]}
    base = corpus.questions(split="test")
    assert len(base) == 120
    for frozen in base:
        extended = by_id[frozen["qid"]]
        for field in (
            "question",
            "profile_id",
            "question_type",
            "expected_tx_keys",
            "expected_document_keys",
            "month",
            "target",
        ):
            assert extended.get(field) == frozen.get(field)
    for row in query_set["queries"]:
        if row.get("answerable") is False:
            assert row["question_type"] == "unanswerable"
            assert row["expected_tx_keys"] == []
            assert row["expected_document_keys"] == []
    receipt_rows = [
        row for row in query_set["queries"] if row["question_type"] == "receipt"
    ]
    scanned_rows = [
        row for row in query_set["queries"] if row["question_type"] == "scanned_statement"
    ]
    assert all("receipt" in row["expected_doc_kinds"] for row in receipt_rows)
    assert all("scanned" in row["expected_doc_kinds"] for row in scanned_rows)
    assert all("text" in row["expected_doc_kinds"] for row in scanned_rows)


def test_unanswerable_and_doc_kind_scoring(monkeypatch):
    corpus = SimpleNamespace(
        transactions=[
            {
                "profile_id": "P09",
                "tx_key": "tx1",
                "external_tx_id": "ext1",
            }
        ],
        documents=[
            {
                "profile_id": "P09",
                "doc_key": "doc1",
                "sha256": "sha1",
                "doc_kind": "statement",
            },
            {
                "profile_id": "P09",
                "doc_key": "doc2",
                "sha256": "sha2",
                "doc_kind": "scanned_statement",
            },
        ],
    )

    def fake_strategy(query, *, kind, **kwargs):
        if query == "answer":
            if kind == "transaction":
                return [
                    {
                        "workspace_id": "P09",
                        "kind": "transaction",
                        "external_tx_id": "ext1",
                        "score": 0.9,
                    }
                ]
            return [
                {
                    "workspace_id": "P09",
                    "kind": "document",
                    "document_id": "d1",
                    "score": 0.8,
                }
            ]
        if query == "false-citation":
            if kind == "transaction":
                return [
                    {
                        "workspace_id": "P09",
                        "kind": "transaction",
                        "external_tx_id": "ext1",
                        "score": 0.4,
                    }
                ]
        return []

    monkeypatch.setattr(
        "pvcfo.benchmark.retrieval._strategy_results", fake_strategy
    )
    questions = [
        {
            "qid": "q1",
            "profile_id": "P09",
            "question": "answer",
            "question_type": "merchant",
            "language": "en",
            "answerable": True,
            "expected_tx_keys": ["tx1"],
            "expected_document_keys": ["doc1", "doc2"],
        },
        {
            "qid": "q2",
            "profile_id": "P09",
            "question": "abstain",
            "question_type": "unanswerable",
            "language": "de",
            "answerable": False,
            "expected_tx_keys": [],
            "expected_document_keys": [],
        },
        {
            "qid": "q3",
            "profile_id": "P09",
            "question": "false-citation",
            "question_type": "unanswerable",
            "language": "fr",
            "answerable": False,
            "expected_tx_keys": [],
            "expected_document_keys": [],
        },
    ]
    result = evaluate_question_set(
        questions,
        corpus=corpus,
        index=None,
        workspace_id="P09",
        settings=SimpleNamespace(),
        document_id_to_sha={"d1": "sha1"},
        evaluate_documents=True,
    )
    assert result["transactions"]["queries_attempted"] == 1
    assert result["transactions"]["recall_at_10"] == 1.0
    assert result["documents"]["queries_attempted"] == 1
    assert result["documents"]["recall_at_10"] == 1.0
    assert result["documents"]["expected_recall_at_10"] == 0.5
    doc_row = result["documents"]["rows"][0]
    assert doc_row["expected_doc_kinds"] == ["scanned", "text"]
    assert doc_row["doc_kind_hits"] == {"scanned": False, "text": True}
    assert result["documents"]["coverage_by_doc_kind"] == {
        "scanned": {"queries": 1, "hits": 0, "coverage": 0.0},
        "text": {"queries": 1, "hits": 1, "coverage": 1.0},
    }
    unanswerable = result["unanswerable"]
    assert unanswerable["queries_attempted"] == 2
    assert unanswerable["abstained_queries"] == 1
    assert unanswerable["false_citation_queries"] == 1
    assert unanswerable["abstention_rate"] == 0.5
    assert unanswerable["false_positive_rate"] == 0.5
    assert unanswerable["per_track"]["transaction"]["abstention_rate"] == 0.5
    assert unanswerable["per_track"]["document"]["abstention_rate"] == 1.0
    assert len(result["transactions"]["rows"]) == 1
    assert len(result["documents"]["rows"]) == 1
