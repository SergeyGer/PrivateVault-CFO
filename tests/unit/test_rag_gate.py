"""Unit tests for the deterministic RAG evidence acceptance gate (RAG-HARD-01)."""

from __future__ import annotations

import pytest

from pvcfo.rag.gate import (
    ABSTENTION_STATUSES,
    STATUS_INSUFFICIENT_EVIDENCE,
    STATUS_NOT_FOUND,
    STATUS_REQUIRES_CLARIFICATION,
    STATUS_SUPPORTED,
    analyze_query,
    gate_candidates,
)


def _tx(**overrides):
    row = {
        "kind": "transaction",
        "entity_id": "tx-entity-1",
        "external_tx_id": "tx-1",
        "document_id": None,
        "document_sha256": None,
        "workspace_id": "P09",
        "source": "transaction",
        "snippet": (
            "date: 2025-12-01\ncurrency: EUR\ncategory: housing\n"
            "counterparty: Wohnbau AG\ndescription: Lastschrift"
        ),
        "score": 1.2,
        "date": "2025-12-01",
        "category": "housing",
        "semantic_similarity": 0.0,
        "lexical_score": 1.2,
    }
    row.update(overrides)
    return row


def _doc(**overrides):
    row = {
        "kind": "document",
        "entity_id": "doc-1",
        "external_tx_id": None,
        "document_id": "doc-1",
        "document_sha256": "sha-doc-1",
        "workspace_id": "P09",
        "source": "document",
        "snippet": "Kontoauszug Dezember 2025: Wohnbau AG Lastschrift",
        "score": 1.1,
        "date": "2025-12-31",
        "category": None,
        "page": 1,
        "chunk_index": 0,
    }
    row.update(overrides)
    return row


def test_gate_accepts_valid_transaction_and_document_citations():
    query = "Which December 2025 transactions were with Wohnbau AG?"
    result = gate_candidates(
        query,
        [_tx(), _tx(entity_id="tx-2", external_tx_id="tx-2"), _doc()],
        workspace_id="P09",
    )
    assert result["status"] == STATUS_SUPPORTED
    assert result["abstained"] is False
    assert result["counts"]["transactions"] == 2
    assert result["counts"]["documents"] == 1
    assert {item["external_tx_id"] for item in result["transaction_citations"]} == {"tx-1", "tx-2"}
    assert [item["document_id"] for item in result["document_citations"]] == ["doc-1"]
    assert result["diagnostics"]["llm_used"] is False
    assert result["diagnostics"]["deterministic"] is True


@pytest.mark.parametrize(
    ("candidate", "expected_status"),
    [
        (_tx(workspace_id="P10"), STATUS_INSUFFICIENT_EVIDENCE),
        (_tx(source="document"), STATUS_INSUFFICIENT_EVIDENCE),
        (_tx(snippet=""), STATUS_INSUFFICIENT_EVIDENCE),
        (_tx(external_tx_id=None), STATUS_INSUFFICIENT_EVIDENCE),
        (_tx(score=0.05), STATUS_INSUFFICIENT_EVIDENCE),
        (_tx(date="2025-11-01"), STATUS_NOT_FOUND),
        (
            _tx(
                snippet="date: 2025-12-01\ncategory: housing\ncounterparty: Someone Else\ndescription: X"
            ),
            STATUS_NOT_FOUND,
        ),
    ],
)
def test_gate_validation_rejects_bad_candidates(candidate, expected_status):
    result = gate_candidates(
        "Which December 2025 transactions were with Wohnbau AG?",
        [candidate],
        workspace_id="P09",
    )
    assert result["status"] == expected_status
    assert result["status"] in ABSTENTION_STATUSES
    assert result["citations"] == []


def test_gate_rejects_category_mismatch_for_category_queries():
    result = gate_candidates(
        "What were my Groceries expenses in March 2026?",
        [
            _tx(
                date="2026-03-01",
                category="utilities",
                snippet="date: 2026-03-01\ncategory: utilities\ncounterparty: Stadtwerke Energie",
            )
        ],
        workspace_id="P09",
    )
    assert result["status"] == STATUS_NOT_FOUND
    assert "category_mismatch" in result["diagnostics"]["rejections"]


def test_gate_requires_required_entity_when_no_merchant_or_category():
    # February 2024 exists in the index, but no evidence mentions childcare.
    result = gate_candidates(
        "How much did I spend on childcare in February 2024?",
        [_tx(date="2024-02-01", snippet="date: 2024-02-01\ncategory: groceries\ncounterparty: Rheinmarkt")],
        workspace_id="P09",
    )
    assert result["status"] == STATUS_NOT_FOUND
    assert "target_term_missing" in result["diagnostics"]["rejections"]


def test_gate_requires_primary_document_kind_for_receipt_csv_and_scan():
    receipt_query = "Which receipt is evidence of my Rheinmarkt purchase on 1 February 2024?"
    # A valid linked transaction exists, but the requested receipt does not.
    result = gate_candidates(
        receipt_query,
        [
            _tx(
                external_tx_id="tx-receipt",
                date="2024-02-01",
                snippet="date: 2024-02-01\ncategory: groceries\ncounterparty: Rheinmarkt",
                category="groceries",
            )
        ],
        workspace_id="P09",
    )
    assert result["status"] == STATUS_NOT_FOUND
    assert result["citations"] == []

    csv_query = "Which Rheinmarkt transactions are in my CSV export for March 2025?"
    csv_doc = _doc(
        document_id="csv-1",
        document_sha256="sha-csv-1",
        date="2025-03-31",
        snippet="Rheinmarkt CSV export March 2025",
    )
    statement_doc = _doc(
        document_id="doc-source",
        document_sha256="sha-source",
        date="2025-03-31",
        snippet="Kontoauszug März 2025: Rheinmarkt",
    )
    result = gate_candidates(
        csv_query,
        [_tx(date="2025-03-01", category="groceries"), csv_doc, statement_doc],
        workspace_id="P09",
        document_kinds={"sha-csv-1": "csv", "sha-source": "statement"},
    )
    assert result["status"] == STATUS_SUPPORTED
    assert {item["document_id"] for item in result["document_citations"]} == {"csv-1", "doc-source"}

    no_csv = gate_candidates(
        csv_query,
        [statement_doc, _tx(date="2025-03-01", category="groceries")],
        workspace_id="P09",
        document_kinds={"sha-source": "statement"},
    )
    assert no_csv["status"] == STATUS_NOT_FOUND
    assert no_csv["citations"] == []


@pytest.mark.parametrize(
    ("question", "expected_reason"),
    [
        ("Which Rheinmarkt transactions did I make in December?", "month_without_year"),
        ("Show me my groceries spending last month.", "relative_period"),
        ("Which transactions did I have with Rheinmarkt and Wohnbau AG in March 2024?", "multiple_merchants"),
        ("What were my Groceries and Housing expenses in March 2024?", "multiple_categories"),
        ("Which groceries payments did I make to Wohnbau AG in March 2024?", "merchant_category_conflict"),
    ],
)
def test_gate_requests_clarification_for_ambiguous_or_conflicting_queries(question, expected_reason):
    result = gate_candidates(question, [], workspace_id="P09")
    assert result["status"] == STATUS_REQUIRES_CLARIFICATION
    assert result["clarification_required"] is True
    assert result["abstained"] is True
    assert result["citations"] == []
    signals = result["signals"]
    assert expected_reason in (signals["conflicts"] + signals["ambiguities"])


def test_gate_returns_insufficient_evidence_for_malformed_candidates_and_not_found_for_out_of_domain():
    malformed = gate_candidates(
        "Which December 2025 transactions were with Wohnbau AG?",
        [_tx(snippet="")],
        workspace_id="P09",
    )
    assert malformed["status"] == STATUS_INSUFFICIENT_EVIDENCE
    assert malformed["abstained"] is True

    out_of_domain = gate_candidates("What is my credit score?", [], workspace_id="P09")
    assert out_of_domain["status"] == STATUS_NOT_FOUND
    assert out_of_domain["abstained"] is True


def test_query_analysis_handles_multilingual_dates_categories_and_aliases():
    german = analyze_query("Welche Ausgaben für Lebensmittel hatte ich im Februar 2024?")
    assert german["month"] == 2 and german["year"] == 2024
    assert german["category"] == "groceries"
    assert german["searchable"] is True and german["requires_clarification"] is False

    french = analyze_query("Quelles dépenses de courses ai-je eues en décembre 2024 ?")
    assert french["month"] == 12 and french["year"] == 2024
    assert french["category"] == "groceries"
    assert french["searchable"] is True

    alias = analyze_query("Which payments to Fit Pulse did I make in January 2024?")
    assert alias["merchant"] == "FitPulse"
    assert alias["month"] == 1 and alias["year"] == 2024

    receipt = analyze_query("Which receipt is evidence of my Rheinmarkt purchase on 1 February 2024?")
    assert receipt["doc_kind_hint"] == "receipt"
    assert receipt["days"] == [1]
    assert receipt["merchant"] == "Rheinmarkt"
