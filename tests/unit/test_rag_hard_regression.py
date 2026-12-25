"""Mandatory regression for the nine failed unanswerable questions from rc.3.

The old hard-set questions are retained verbatim.  This test feeds the gate a
candidate pool containing every P09/P10 transaction and document-label record
from the frozen corpus (so the gate cannot pass merely because retrieval was
unavailable) and requires all nine to abstain without citations.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from pvcfo.config import get_settings
from pvcfo.rag.gate import ABSTENTION_STATUSES, gate_candidates

ROOT = Path(__file__).resolve().parents[2]


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _candidate_pool() -> tuple[dict[str, list[dict]], dict[str, str], list[dict]]:
    settings = get_settings()
    corpus_root = settings.synthetic_path
    transactions = _load_jsonl(corpus_root / "transactions.jsonl")
    documents = _load_jsonl(corpus_root / "documents" / "documents.jsonl")
    by_tx_key = {str(tx["tx_key"]): tx for tx in transactions}
    pools: dict[str, list[dict]] = defaultdict(list)
    document_kinds: dict[str, str] = {}
    for profile in ("P09", "P10"):
        for tx in transactions:
            if tx["profile_id"] != profile:
                continue
            snippet = (
                f"date: {tx['booking_date']}\ncurrency: {tx['currency']}\n"
                f"category: {tx['category']}\ncounterparty: {tx['counterparty']}\n"
                f"description: {tx['description']}"
            )
            pools[profile].append(
                {
                    "kind": "transaction",
                    "entity_id": tx["tx_key"],
                    "external_tx_id": tx["external_tx_id"],
                    "document_id": None,
                    "document_sha256": None,
                    "workspace_id": profile,
                    "source": "transaction",
                    "snippet": snippet,
                    "score": 1.0,
                    "date": tx["booking_date"],
                    "category": tx["category"],
                }
            )
        for doc in documents:
            if doc["profile_id"] != profile:
                continue
            document_kinds[str(doc["sha256"])] = str(doc["doc_kind"])
            names = sorted(
                {
                    str(by_tx_key[str(key)]["counterparty"])
                    for key in (doc.get("source_tx_keys") or [])
                    if str(key) in by_tx_key
                }
            )[:8]
            snippet = (
                f"{doc['doc_key']} {doc.get('account_key')} "
                f"{' '.join(names)} period {doc['period']['start']} {doc['period']['end']}"
            )
            pools[profile].append(
                {
                    "kind": "document",
                    "entity_id": doc["doc_key"],
                    "external_tx_id": None,
                    "document_id": doc["doc_key"],
                    "document_sha256": doc["sha256"],
                    "workspace_id": profile,
                    "source": "document",
                    "snippet": snippet,
                    "score": 0.9,
                    "date": doc["period"]["end"],
                    "category": None,
                }
            )
    questions = _load_jsonl(ROOT / "datasets/synthetic/retrieval_queries_v2/questions.jsonl")
    failed = [row for row in questions if not row["answerable"]]
    return pools, document_kinds, failed


def test_nine_old_unanswerable_questions_abstain_without_citations():
    pools, document_kinds, questions = _candidate_pool()
    assert len(questions) == 9
    for question in questions:
        result = gate_candidates(
            question["question"],
            pools[question["profile_id"]],
            workspace_id=question["profile_id"],
            document_kinds=document_kinds,
        )
        assert result["status"] in ABSTENTION_STATUSES, (question["qid"], result["status"])
        assert result["abstained"] is True, question["qid"]
        assert result["citations"] == [], question["qid"]
        assert result["counts"]["citations"] == 0, question["qid"]
        assert result["diagnostics"]["llm_used"] is False
