"""Retrieval evaluation over the local masked Qdrant index (FR-08)."""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

from pvcfo.benchmark.corpus import (
    CorpusData,
    expected_document_hashes,
)
from pvcfo.config import Settings
from pvcfo.rag.index import RagIndex
from pvcfo.rag.retrieval import search, search_hybrid

PROFILE_RE = re.compile(r"(?:^|[-_])(P\d{2})(?:[-_]|$)")


def rebuild_index_for_workspace(
    session: Any,
    settings: Settings,
    workspace_id: str,
    index: RagIndex,
    *,
    recreate_collection: bool = False,
) -> dict[str, Any]:
    return index.rebuild_index(
        session,
        workspace_id,
        recreate_collection=recreate_collection,
        verify=True,
    )


def _tx_external_map(corpus: CorpusData) -> dict[str, str]:
    return {
        str(item.get("tx_key")): str(item.get("external_tx_id") or item.get("tx_key"))
        for item in corpus.transactions
        if item.get("tx_key")
    }


def _document_id_to_sha(session: Any, workspace_id: str) -> dict[str, str]:
    from sqlalchemy import select

    from pvcfo.db.models import Document

    rows = session.scalars(
        select(Document).where(Document.workspace_id == workspace_id)
    )
    return {str(row.id): str(row.sha256) for row in rows if row.sha256}


def _workspace_has_document_chunks(session: Any, workspace_id: str) -> bool:
    from sqlalchemy import func, select

    from pvcfo.db.models import Document, DocumentChunk

    count = session.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(Document.workspace_id == workspace_id)
    )
    return bool(count)


def _search_with_retry(function: Any, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
    """Retry a transient local Qdrant failure without hiding it from failures."""

    last_error: Exception | None = None
    for attempt in range(3):
        try:
            return list(function(*args, **kwargs))
        except Exception as exc:  # noqa: BLE001 - caller records the final failure
            last_error = exc
            if attempt < 2:
                time.sleep(0.25 * (attempt + 1))
    assert last_error is not None
    raise last_error


def _hit_metrics(
    expected: set[str], got: set[str]
) -> tuple[float, float, float]:
    if not expected:
        return 0.0, 0.0, 0.0
    if not got:
        return 0.0, 0.0, 0.0
    intersection = expected & got
    recall_any = 1.0 if intersection else 0.0
    expected_recall = len(intersection) / len(expected)
    precision = len(intersection) / len(got)
    return recall_any, expected_recall, precision


def evaluate_question_set(
    questions: list[dict[str, Any]],
    *,
    corpus: CorpusData,
    index: RagIndex,
    workspace_id: str,
    settings: Settings,
    top_k: int = 10,
    document_id_to_sha: dict[str, str] | None = None,
    evaluate_documents: bool = True,
) -> dict[str, Any]:
    tx_external = _tx_external_map(corpus)
    doc_sha_map = document_id_to_sha or {}
    tx_rows: list[dict[str, Any]] = []
    doc_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    tx_attempted = 0
    doc_attempted = 0
    for question in questions:
        qid = question.get("qid")
        text = str(question.get("question") or "")
        expected_tx = {tx_external.get(str(key), str(key)) for key in question.get("expected_tx_keys") or []}
        expected_doc = expected_document_hashes(
            corpus, question.get("expected_document_keys") or []
        )
        tx_attempted += 1
        try:
            results = _search_with_retry(
                search_hybrid,
                text,
                workspace_id=workspace_id,
                top_k=top_k,
                kind="transaction",
                settings=settings,
                index=index,
            )
            if not results:
                results = _search_with_retry(
                    search,
                    text,
                    workspace_id=workspace_id,
                    top_k=top_k,
                    kind="transaction",
                    settings=settings,
                    index=index,
                )
            got_tx = {
                str(item.get("external_tx_id"))
                for item in results
                if item.get("external_tx_id")
            }
            recall_any, expected_recall, precision = _hit_metrics(expected_tx, got_tx)
            tx_rows.append(
                {
                    "qid": qid,
                    "question_type": question.get("question_type"),
                    "expected_count": len(expected_tx),
                    "hit": bool(recall_any),
                    "expected_recall": round(expected_recall, 6),
                    "citation_precision": round(precision, 6),
                    "returned": len(got_tx),
                }
            )
        except Exception as exc:  # noqa: BLE001
            failures.append({"qid": qid, "kind": "transaction", "error": type(exc).__name__})
        if expected_doc and evaluate_documents:
            doc_attempted += 1
            try:
                results = _search_with_retry(
                    search_hybrid,
                    text,
                    workspace_id=workspace_id,
                    top_k=top_k,
                    kind="document",
                    settings=settings,
                    index=index,
                )
                if not results:
                    results = _search_with_retry(
                        search,
                        text,
                        workspace_id=workspace_id,
                        top_k=top_k,
                        kind="document",
                        settings=settings,
                        index=index,
                    )
                got_doc = {
                    doc_sha_map.get(str(item.get("document_id")))
                    for item in results
                    if item.get("document_id")
                }
                got_doc.discard(None)
                recall_any, expected_recall, precision = _hit_metrics(expected_doc, got_doc)
                doc_rows.append(
                    {
                        "qid": qid,
                        "expected_count": len(expected_doc),
                        "hit": bool(recall_any),
                        "expected_recall": round(expected_recall, 6),
                        "citation_precision": round(precision, 6),
                        "returned": len(got_doc),
                    }
                )
            except Exception as exc:  # noqa: BLE001
                failures.append({"qid": qid, "kind": "document", "error": type(exc).__name__})

    def summarize(rows: list[dict[str, Any]], attempted: int) -> dict[str, Any]:
        if not rows:
            return {
                "queries_attempted": attempted,
                "queries": 0,
                "queries_failed": max(0, attempted),
                "recall_at_10": 0.0 if attempted else None,
                "expected_recall_at_10": 0.0 if attempted else None,
                "citation_precision": None,
            }
        hits_all = sum(1 for row in rows if row["hit"])
        return {
            "queries_attempted": attempted,
            "queries": len(rows),
            "queries_failed": max(0, attempted - len(rows)),
            # Honest denominator: failed queries count as misses.
            "recall_at_10": round(hits_all / attempted, 6) if attempted else None,
            "recall_at_10_observed": round(hits_all / len(rows), 6),
            "expected_recall_at_10": round(
                sum(row["expected_recall"] for row in rows) / max(attempted, len(rows)), 6
            ),
            "citation_precision": round(
                sum(row["citation_precision"] for row in rows) / len(rows), 6
            ),
            "mean_returned": round(sum(row["returned"] for row in rows) / len(rows), 3),
        }

    return {
        "top_k": top_k,
        "transactions": {
            "status": "RAN" if tx_rows else ("NOT_RUN" if tx_attempted == 0 else "FAILED"),
            **summarize(tx_rows, tx_attempted),
            "rows": tx_rows,
        },
        "documents": {
            "status": "RAN" if doc_rows else ("NOT_RUN" if doc_attempted == 0 else "FAILED"),
            "reason": (
                None
                if doc_rows
                else (
                    "No indexed Document/DocumentChunk rows for this workspace; "
                    "direct-seeded benchmark workspaces contain transactions only."
                    if evaluate_documents
                    else "Workspace has no Document/DocumentChunk rows; document retrieval not run."
                )
            ),
            **summarize(doc_rows, doc_attempted),
            "rows": doc_rows,
        },
        "failures": failures,
    }


def evaluate_retrieval(
    corpus: CorpusData,
    *,
    profiles: dict[str, dict[str, Any]],
    index: RagIndex,
    questions: list[dict[str, Any]],
    top_k: int = 10,
) -> dict[str, Any]:
    """Evaluate test retrieval questions grouped by profile.

    ``profiles[profile_id]`` must contain ``settings``, ``session`` and
    ``workspace_id``.  Transaction retrieval is always evaluated; document
    retrieval is reported NOT_RUN when the workspace has no document chunks.
    """

    per_profile: dict[str, Any] = {}
    all_tx_rows: list[dict[str, Any]] = []
    all_doc_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for profile_id, spec in sorted(profiles.items()):
        profile_questions = [
            item for item in questions if item.get("profile_id") == profile_id
        ]
        if not profile_questions:
            continue
        doc_map = _document_id_to_sha(spec["session"], spec["workspace_id"])
        has_doc_chunks = _workspace_has_document_chunks(spec["session"], spec["workspace_id"])
        result = evaluate_question_set(
            profile_questions,
            corpus=corpus,
            index=index,
            workspace_id=spec["workspace_id"],
            settings=spec["settings"],
            top_k=top_k,
            document_id_to_sha=doc_map,
            evaluate_documents=bool(doc_map) and has_doc_chunks,
        )
        per_profile[profile_id] = result
        all_tx_rows.extend(result["transactions"]["rows"])
        all_doc_rows.extend(result["documents"]["rows"])
        failures.extend(result["failures"])

    def aggregate(rows: list[dict[str, Any]], key: str, *, denominator: int | None = None) -> float | None:
        if not rows:
            return None
        base = denominator if denominator is not None else len(rows)
        if base <= 0:
            return None
        return round(sum(float(row[key]) for row in rows) / base, 6)

    tx_attempted = sum(
        int((item.get("transactions") or {}).get("queries_attempted") or 0)
        for item in per_profile.values()
    )
    tx_failed = sum(
        int((item.get("transactions") or {}).get("queries_failed") or 0)
        for item in per_profile.values()
    )
    doc_attempted = sum(
        int((item.get("documents") or {}).get("queries_attempted") or 0)
        for item in per_profile.values()
    )
    tx_hits = sum(1 for row in all_tx_rows if row["hit"])
    return {
        "method": (
            "Query the local masked Qdrant index with the labelled question text, "
            "top_k=10, kind-filtered to transactions/documents, workspace-filtered. "
            "The RAG module's deterministic hybrid lexical+metadata retriever is used "
            "with vector-search fallback. No test-label tuning is performed by this harness. "
            "Failed queries are counted as misses in recall@10."
        ),
        "retrieval_strategy": "hybrid_lexical_metadata_with_vector_fallback",
        "embedding_provider": getattr(index.embedder, "provider", None),
        "embedding_model": getattr(index.embedder, "model", None),
        "transaction_recall_at_10": round(tx_hits / tx_attempted, 6) if tx_attempted else None,
        "transaction_recall_at_10_observed": round(tx_hits / len(all_tx_rows), 6)
        if all_tx_rows
        else None,
        "transaction_expected_recall_at_10": aggregate(
            all_tx_rows, "expected_recall", denominator=tx_attempted or None
        ),
        "transaction_citation_precision": aggregate(all_tx_rows, "citation_precision"),
        "transaction_queries": len(all_tx_rows),
        "transaction_queries_attempted": tx_attempted,
        "transaction_queries_failed": tx_failed,
        "document_status": (
            "RAN"
            if all_doc_rows
            else ("FAILED" if doc_attempted else "NOT_RUN")
        ),
        "document_reason": (
            None
            if all_doc_rows
            else "Direct-seeded benchmark workspaces have no Document/DocumentChunk rows; "
            "document recall was not fabricated. Use an ingestion-seeded profile DB/Qdrant index "
            "to evaluate document retrieval."
        ),
        "document_recall_at_10": aggregate(all_doc_rows, "hit", denominator=doc_attempted or None),
        "document_citation_precision": aggregate(all_doc_rows, "citation_precision"),
        "document_queries": len(all_doc_rows),
        "document_queries_attempted": doc_attempted,
        "per_profile": per_profile,
        "failures": failures,
    }


def evaluate_profile_db_documents(
    corpus: CorpusData,
    settings: Settings,
    *,
    profile_db: str | Path | None,
    questions: list[dict[str, Any]],
    top_k: int = 10,
) -> dict[str, Any]:
    """Evaluate document retrieval from an ingestion-seeded SQLite profile DB.

    The DB must contain Document/DocumentChunk rows.  A throwaway unique Qdrant
    collection is built from authoritative rows and deleted afterwards.  If the
    DB/collection is unavailable the result is NOT_RUN (never fabricated).
    """

    import uuid

    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker

    from pvcfo.db.models import Document as DocumentModel
    from pvcfo.db.models import DocumentChunk
    from pvcfo.db.models import Transaction as TransactionModel
    from pvcfo.db.session import create_engine_for_url

    path = Path(profile_db) if profile_db else (settings.data_path / "pvcfo.db")
    if not path.is_file():
        return {
            "status": "NOT_RUN",
            "reason": f"Profile DB not found at {path}; document recall not evaluated.",
        }
    try:
        engine = create_engine_for_url(f"sqlite:///{path}")
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        session = factory()
    except Exception as exc:  # noqa: BLE001
        return {"status": "NOT_RUN", "reason": f"Profile DB could not be opened: {type(exc).__name__}"}
    collection = f"pvcfo_bench_docs_{uuid.uuid4().hex[:16]}"
    index: RagIndex | None = None
    try:
        workspaces = list(
            session.scalars(
                select(DocumentModel.workspace_id)
                .join(DocumentChunk, DocumentChunk.document_id == DocumentModel.id)
                .distinct()
            )
        )
        if not workspaces:
            return {
                "status": "NOT_RUN",
                "reason": "Profile DB has no Document/DocumentChunk rows; document recall not evaluated.",
            }
        profile_results: dict[str, Any] = {}
        for workspace_id in workspaces:
            profile_id = None
            external_ids = list(
                session.scalars(
                    select(TransactionModel.external_tx_id)
                    .where(TransactionModel.workspace_id == workspace_id)
                    .limit(200)
                )
            )
            for external in external_ids:
                if not external:
                    continue
                match = PROFILE_RE.search(str(external))
                if match:
                    profile_id = match.group(1)
                    break
            if profile_id is None:
                filenames = list(
                    session.scalars(
                        select(DocumentModel.filename).where(
                            DocumentModel.workspace_id == workspace_id
                        )
                    )
                )
                for filename in filenames:
                    match = PROFILE_RE.search(str(filename or ""))
                    if match:
                        profile_id = match.group(1)
                        break
            if profile_id not in {item.get("profile_id") for item in questions}:
                continue
            profile_questions = [
                item for item in questions if item.get("profile_id") == profile_id
            ]
            if not profile_questions:
                continue
            p_settings = settings.model_copy(
                update={
                    "database_url": f"sqlite:///{path}",
                    "workspace_id": str(workspace_id),
                    "qdrant_collection": collection,
                }
            )
            index = RagIndex(settings=p_settings, collection=collection, timeout=3.0)
            rebuild_index_for_workspace(
                session,
                p_settings,
                str(workspace_id),
                index,
                recreate_collection=not profile_results,
            )
            doc_map = _document_id_to_sha(session, str(workspace_id))
            result = evaluate_question_set(
                profile_questions,
                corpus=corpus,
                index=index,
                workspace_id=str(workspace_id),
                settings=p_settings,
                top_k=top_k,
                document_id_to_sha=doc_map,
                evaluate_documents=True,
            )
            profile_results[profile_id] = {
                "workspace_id": str(workspace_id),
                "documents": result["documents"],
                "failures": result["failures"],
            }
        if not profile_results:
            return {
                "status": "NOT_RUN",
                "reason": "Profile DB documents did not map to P09/P10 test profiles.",
            }
        rows = [
            row
            for item in profile_results.values()
            for row in item["documents"].get("rows", [])
        ]
        if not rows:
            return {
                "status": "NOT_RUN",
                "reason": "Document retrieval returned no rows.",
                "profiles": profile_results,
            }
        return {
            "status": "RAN",
            "profiles": profile_results,
            "document_queries": len(rows),
            "document_recall_at_10": round(
                sum(1 for row in rows if row["hit"]) / len(rows), 6
            ),
            "document_citation_precision": round(
                sum(row["citation_precision"] for row in rows) / len(rows), 6
            ),
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "status": "NOT_RUN",
            "reason": f"Document index unavailable: {type(exc).__name__}",
            "detail": getattr(exc, "details", str(exc)),
        }
    finally:
        try:
            if index is not None:
                from qdrant_client import QdrantClient

                client = QdrantClient(
                    url=settings.qdrant_url,
                    api_key=settings.qdrant_api_key or None,
                    timeout=3.0,
                )
                if client.collection_exists(collection):
                    client.delete_collection(collection)
                client.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            session.close()
            engine.dispose()
        except Exception:  # noqa: BLE001
            pass
