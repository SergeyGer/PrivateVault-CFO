"""Isolation and strategy reporting tests for benchmark retrieval."""

from __future__ import annotations

from types import SimpleNamespace

from pvcfo.benchmark.retrieval import _cross_profile_violations, _profile_maps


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
