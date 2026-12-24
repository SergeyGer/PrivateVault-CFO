"""Retrieval evaluation over the local masked Qdrant index (FR-08)."""

from __future__ import annotations

import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from pvcfo.benchmark.corpus import (
    CorpusData,
    corpus_manifest_digest,
    document_kind_group,
    expected_document_hashes,
    query_counts,
)
from pvcfo.config import Settings
from pvcfo.rag.index import RagIndex
from pvcfo.rag.retrieval import (
    HYBRID_RERANK_STRATEGY,
    search,
    search_hybrid,
    search_hybrid_reranked,
)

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


def _profile_maps(corpus: CorpusData) -> tuple[dict[str, str], dict[str, str]]:
    """Map external transaction ids and document SHA-256 values to profiles."""

    tx_profile = {
        str(item.get("external_tx_id") or item.get("tx_key")): str(item.get("profile_id"))
        for item in corpus.transactions
        if item.get("external_tx_id") or item.get("tx_key")
    }
    doc_profile = {
        str(item.get("sha256")): str(item.get("profile_id"))
        for item in corpus.documents
        if item.get("sha256")
    }
    return tx_profile, doc_profile


def _cross_profile_violations(
    results: list[dict[str, Any]],
    *,
    workspace_id: str,
    tx_profile: dict[str, str],
    doc_profile: dict[str, str],
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    for item in results:
        payload_workspace = item.get("workspace_id")
        if payload_workspace and str(payload_workspace) != str(workspace_id):
            violations.append(
                {
                    "reason": "workspace_mismatch",
                    "returned_workspace": str(payload_workspace),
                    "kind": item.get("kind"),
                }
            )
        external = item.get("external_tx_id")
        if external and str(external) in tx_profile and tx_profile[str(external)] != workspace_id:
            violations.append(
                {
                    "reason": "transaction_from_other_profile",
                    "kind": item.get("kind"),
                    "profile_id": tx_profile[str(external)],
                }
            )
        doc_sha = item.get("document_sha256")
        if doc_sha and str(doc_sha) in doc_profile:
            returned_profile = doc_profile[str(doc_sha)]
            if returned_profile != workspace_id:
                violations.append(
                    {
                        "reason": "document_from_other_profile",
                        "kind": item.get("kind"),
                        "profile_id": returned_profile,
                    }
                )
    return violations


def _strategy_results(
    query: str,
    *,
    workspace_id: str,
    kind: str,
    top_k: int,
    settings: Settings,
    index: RagIndex,
    strategy: str,
) -> list[dict[str, Any]]:
    """Dispatch by named retrieval strategy with vector fallback.

    ``hybrid_lexical_metadata`` is the legacy baseline; the default
    ``hybrid_semantic_lexical_reranked`` is the PV-1104 path.
    """

    if strategy == HYBRID_RERANK_STRATEGY:
        results = _search_with_retry(
            search_hybrid_reranked,
            query,
            workspace_id=workspace_id,
            top_k=top_k,
            kind=kind,
            settings=settings,
            index=index,
        )
        if results:
            return results
        results = _search_with_retry(
            search_hybrid,
            query,
            workspace_id=workspace_id,
            top_k=top_k,
            kind=kind,
            settings=settings,
            index=index,
        )
        if results:
            return results
        return _search_with_retry(
            search,
            query,
            workspace_id=workspace_id,
            top_k=top_k,
            kind=kind,
            settings=settings,
            index=index,
        )
    if strategy == "hybrid_lexical_metadata":
        results = _search_with_retry(
            search_hybrid,
            query,
            workspace_id=workspace_id,
            top_k=top_k,
            kind=kind,
            settings=settings,
            index=index,
        )
        if results:
            return results
        return _search_with_retry(
            search,
            query,
            workspace_id=workspace_id,
            top_k=top_k,
            kind=kind,
            settings=settings,
            index=index,
        )
    return _search_with_retry(
        search,
        query,
        workspace_id=workspace_id,
        top_k=top_k,
        kind=kind,
        settings=settings,
        index=index,
    )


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


UNANSWERABLE_DEFINITION = (
    "Unanswerable questions have no supporting evidence in the frozen corpus. "
    "They are excluded from recall/precision denominators. An unanswerable "
    "query abstains only when every enabled retrieval track returns zero "
    "citations; a false citation (false positive) is any returned citation in "
    "either track. No answer-generation abstention policy is implemented by "
    "this retrieval-only harness."
)


def _is_unanswerable(question: dict[str, Any]) -> bool:
    return (
        question.get("answerable", True) is False
        or str(question.get("question_type") or "").lower() == "unanswerable"
    )


def _question_identity(question: dict[str, Any]) -> dict[str, Any]:
    return {
        "qid": question.get("qid"),
        "profile_id": question.get("profile_id"),
        "question_type": question.get("question_type"),
        "language": question.get("language") or "en",
        "query_set_origin": question.get("query_set_origin") or "frozen_v1",
        "target_doc_kind": question.get("target_doc_kind"),
        "answerable": not _is_unanswerable(question),
    }


def _top_score(results: list[dict[str, Any]]) -> float | None:
    if not results:
        return None
    try:
        return round(float(results[0].get("score")), 6)
    except (TypeError, ValueError):
        return None


def _doc_kind_coverage(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-kind evidence coverage over answerable document rows."""

    kinds = sorted(
        {
            str(kind)
            for row in rows
            for kind in (row.get("expected_doc_kinds") or [])
        }
    )
    out: dict[str, Any] = {}
    for kind in kinds:
        involved = [
            row for row in rows if kind in (row.get("expected_doc_kinds") or [])
        ]
        hits = sum(
            1
            for row in involved
            if bool((row.get("doc_kind_hits") or {}).get(kind))
        )
        out[kind] = {
            "queries": len(involved),
            "hits": hits,
            "coverage": round(hits / len(involved), 6) if involved else None,
        }
    return out


def _summarize_answerable(rows: list[dict[str, Any]], attempted: int) -> dict[str, Any]:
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


def _breakdown(
    rows: list[dict[str, Any]],
    key: str,
    *,
    include_doc_kinds: bool = False,
) -> dict[str, Any]:
    groups = sorted({str(row.get(key) or "unknown") for row in rows})
    out: dict[str, Any] = {}
    for group in groups:
        group_rows = [row for row in rows if str(row.get(key) or "unknown") == group]
        metrics = {
            "queries": len(group_rows),
            "hits": sum(1 for row in group_rows if row["hit"]),
            "recall_at_10": round(
                sum(1 for row in group_rows if row["hit"]) / len(group_rows), 6
            )
            if group_rows
            else None,
            "expected_recall_at_10": round(
                sum(row["expected_recall"] for row in group_rows) / len(group_rows), 6
            )
            if group_rows
            else None,
            "citation_precision": round(
                sum(row["citation_precision"] for row in group_rows) / len(group_rows), 6
            )
            if group_rows
            else None,
        }
        if include_doc_kinds:
            metrics["coverage_by_doc_kind"] = _doc_kind_coverage(group_rows)
        out[group] = metrics
    return out


def _summarize_unanswerable(
    rows: list[dict[str, Any]], attempted: int
) -> dict[str, Any]:
    evaluated = [row for row in rows if row.get("evaluated", True)]
    abstained = [row for row in evaluated if row.get("abstained")]
    false_citations = [row for row in evaluated if row.get("false_citation")]
    per_track: dict[str, Any] = {}
    for track in ("transaction", "document"):
        track_rows = [
            row for row in evaluated if track in (row.get("tracks") or {})
        ]
        if not track_rows:
            continue
        track_abstained = sum(
            1 for row in track_rows if row["tracks"][track]["returned"] == 0
        )
        per_track[track] = {
            "queries_evaluated": len(track_rows),
            "abstained_queries": track_abstained,
            "false_citation_queries": len(track_rows) - track_abstained,
            "abstention_rate": round(track_abstained / len(track_rows), 6),
            "false_citation_rate": round(
                (len(track_rows) - track_abstained) / len(track_rows), 6
            ),
        }
    return {
        "status": "RAN" if rows else ("NOT_RUN" if attempted == 0 else "FAILED"),
        "queries_attempted": attempted,
        "queries": len(rows),
        "queries_evaluated": len(evaluated),
        "queries_failed": max(0, attempted - len(evaluated)),
        "abstained_queries": len(abstained),
        "false_citation_queries": len(false_citations),
        "abstention_rate": round(len(abstained) / len(evaluated), 6)
        if evaluated
        else None,
        "false_citation_rate": round(len(false_citations) / len(evaluated), 6)
        if evaluated
        else None,
        "false_positive_rate": round(len(false_citations) / len(evaluated), 6)
        if evaluated
        else None,
        "per_track": per_track,
        "definition": UNANSWERABLE_DEFINITION,
        "rows": rows,
    }


def _unanswerable_breakdown(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    evaluated = [row for row in rows if row.get("evaluated", True)]
    for group in sorted({str(row.get(key) or "unknown") for row in evaluated}):
        group_rows = [row for row in evaluated if str(row.get(key) or "unknown") == group]
        abstained = sum(1 for row in group_rows if row.get("abstained"))
        out[group] = {
            "queries": len(group_rows),
            "abstained_queries": abstained,
            "false_citation_queries": len(group_rows) - abstained,
            "abstention_rate": round(abstained / len(group_rows), 6)
            if group_rows
            else None,
            "false_citation_rate": round(
                (len(group_rows) - abstained) / len(group_rows), 6
            )
            if group_rows
            else None,
        }
    return out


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
    strategy: str = HYBRID_RERANK_STRATEGY,
) -> dict[str, Any]:
    tx_external = _tx_external_map(corpus)
    tx_profile, doc_profile = _profile_maps(corpus)
    doc_sha_map = document_id_to_sha or {}
    sha_to_doc = {
        str(item.get("sha256")): item
        for item in corpus.documents
        if item.get("sha256")
    }
    doc_key_to_kind = {
        str(item.get("doc_key")): str(item.get("doc_kind") or "")
        for item in corpus.documents
        if item.get("doc_key")
    }
    tx_rows: list[dict[str, Any]] = []
    doc_rows: list[dict[str, Any]] = []
    unanswerable_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    cross_profile: list[dict[str, Any]] = []
    tx_attempted = 0
    doc_attempted = 0
    unanswerable_attempted = 0
    for question in questions:
        base_meta = _question_identity(question)
        qid = question.get("qid")
        text = str(question.get("question") or "")
        expected_tx = {
            tx_external.get(str(key), str(key))
            for key in question.get("expected_tx_keys") or []
        }
        expected_doc_keys = [
            str(key) for key in (question.get("expected_document_keys") or [])
        ]
        expected_doc = expected_document_hashes(corpus, expected_doc_keys)
        if _is_unanswerable(question):
            unanswerable_attempted += 1
            tracks: dict[str, Any] = {}
            errors: list[dict[str, Any]] = []
            for track, should_run in (
                ("transaction", True),
                ("document", bool(evaluate_documents)),
            ):
                if not should_run:
                    continue
                try:
                    results = _strategy_results(
                        text,
                        workspace_id=workspace_id,
                        kind=track,
                        top_k=top_k,
                        settings=settings,
                        index=index,
                        strategy=strategy,
                    )
                except Exception as exc:  # noqa: BLE001
                    errors.append(
                        {"kind": track, "error": type(exc).__name__}
                    )
                    failures.append(
                        {"qid": qid, "kind": track, "error": type(exc).__name__, "unanswerable": True}
                    )
                    continue
                cross_profile.extend(
                    _cross_profile_violations(
                        results,
                        workspace_id=workspace_id,
                        tx_profile=tx_profile,
                        doc_profile=doc_profile,
                    )
                )
                tracks[track] = {
                    "returned": len(results),
                    "top_score": _top_score(results),
                    "abstained": not results,
                }
            evaluated = not errors
            abstained = evaluated and bool(tracks) and all(
                track["returned"] == 0 for track in tracks.values()
            )
            false_citation = evaluated and any(
                track["returned"] > 0 for track in tracks.values()
            )
            unanswerable_rows.append(
                {
                    **base_meta,
                    "tracks": tracks,
                    "abstained": abstained,
                    "false_citation": false_citation,
                    "evaluated": evaluated,
                    "errors": errors,
                }
            )
            continue
        if expected_tx:
            tx_attempted += 1
            try:
                results = _strategy_results(
                    text,
                    workspace_id=workspace_id,
                    kind="transaction",
                    top_k=top_k,
                    settings=settings,
                    index=index,
                    strategy=strategy,
                )
                cross_profile.extend(
                    _cross_profile_violations(
                        results,
                        workspace_id=workspace_id,
                        tx_profile=tx_profile,
                        doc_profile=doc_profile,
                    )
                )
                got_tx = {
                    str(item.get("external_tx_id"))
                    for item in results
                    if item.get("external_tx_id")
                }
                recall_any, expected_recall, precision = _hit_metrics(
                    expected_tx, got_tx
                )
                tx_rows.append(
                    {
                        **base_meta,
                        "expected_count": len(expected_tx),
                        "hit": bool(recall_any),
                        "expected_recall": round(expected_recall, 6),
                        "citation_precision": round(precision, 6),
                        "returned": len(got_tx),
                        "top_score": _top_score(results),
                        "abstained": not results,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                failures.append(
                    {"qid": qid, "kind": "transaction", "error": type(exc).__name__}
                )
        if expected_doc and evaluate_documents:
            doc_attempted += 1
            try:
                results = _strategy_results(
                    text,
                    workspace_id=workspace_id,
                    kind="document",
                    top_k=top_k,
                    settings=settings,
                    index=index,
                    strategy=strategy,
                )
                cross_profile.extend(
                    _cross_profile_violations(
                        results,
                        workspace_id=workspace_id,
                        tx_profile=tx_profile,
                        doc_profile=doc_profile,
                    )
                )
                got_doc: set[str] = set()
                retrieved_doc_keys: set[str] = set()
                retrieved_doc_kinds: set[str] = set()
                for item in results:
                    document_id = item.get("document_id")
                    if not document_id:
                        continue
                    sha = doc_sha_map.get(str(document_id))
                    if not sha:
                        continue
                    got_doc.add(sha)
                    info = sha_to_doc.get(str(sha)) or {}
                    if info.get("doc_key"):
                        retrieved_doc_keys.add(str(info["doc_key"]))
                    if info.get("doc_kind"):
                        retrieved_doc_kinds.add(
                            document_kind_group(info.get("doc_kind"))
                        )
                expected_doc_kinds = sorted(
                    {
                        document_kind_group(doc_key_to_kind.get(key))
                        for key in expected_doc_keys
                        if doc_key_to_kind.get(key)
                    }
                )
                expected_keys_by_kind: dict[str, set[str]] = defaultdict(set)
                for key in expected_doc_keys:
                    kind = doc_key_to_kind.get(key)
                    if kind:
                        expected_keys_by_kind[document_kind_group(kind)].add(key)
                doc_kind_hits = {
                    kind: bool(keys & retrieved_doc_keys)
                    for kind, keys in expected_keys_by_kind.items()
                }
                recall_any, expected_recall, precision = _hit_metrics(
                    expected_doc, got_doc
                )
                doc_rows.append(
                    {
                        **base_meta,
                        "expected_count": len(expected_doc),
                        "hit": bool(recall_any),
                        "expected_recall": round(expected_recall, 6),
                        "citation_precision": round(precision, 6),
                        "returned": len(got_doc),
                        "expected_doc_kinds": expected_doc_kinds,
                        "retrieved_doc_kinds": sorted(retrieved_doc_kinds),
                        "doc_kind_hits": doc_kind_hits,
                        "retrieved_doc_keys": sorted(retrieved_doc_keys),
                        "top_score": _top_score(results),
                        "abstained": not results,
                    }
                )
            except Exception as exc:  # noqa: BLE001
                failures.append(
                    {"qid": qid, "kind": "document", "error": type(exc).__name__}
                )

    tx_summary = _summarize_answerable(tx_rows, tx_attempted)
    doc_summary = _summarize_answerable(doc_rows, doc_attempted)
    doc_summary["coverage_by_doc_kind"] = _doc_kind_coverage(doc_rows)
    return {
        "top_k": top_k,
        "transactions": {
            "status": "RAN" if tx_rows else ("NOT_RUN" if tx_attempted == 0 else "FAILED"),
            **tx_summary,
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
            **doc_summary,
            "rows": doc_rows,
        },
        "unanswerable": _summarize_unanswerable(
            unanswerable_rows, unanswerable_attempted
        ),
        "failures": failures,
        "cross_profile_violations": cross_profile,
    }


def evaluate_retrieval(
    corpus: CorpusData,
    *,
    profiles: dict[str, dict[str, Any]],
    index: RagIndex,
    questions: list[dict[str, Any]],
    top_k: int = 10,
    strategy: str = HYBRID_RERANK_STRATEGY,
) -> dict[str, Any]:
    """Evaluate test retrieval questions grouped by profile.

    ``profiles[profile_id]`` must contain ``settings``, ``session`` and
    ``workspace_id``.  Transaction retrieval is always evaluated; document
    retrieval is reported NOT_RUN when the workspace has no document chunks.
    """

    per_profile: dict[str, Any] = {}
    all_tx_rows: list[dict[str, Any]] = []
    all_doc_rows: list[dict[str, Any]] = []
    all_unanswerable_rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    all_cross_profile: list[dict[str, Any]] = []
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
            strategy=strategy,
        )
        per_profile[profile_id] = result
        all_tx_rows.extend(result["transactions"]["rows"])
        all_doc_rows.extend(result["documents"]["rows"])
        all_unanswerable_rows.extend((result.get("unanswerable") or {}).get("rows") or [])
        failures.extend(result["failures"])
        all_cross_profile.extend(result.get("cross_profile_violations") or [])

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
    doc_failed = sum(
        int((item.get("documents") or {}).get("queries_failed") or 0)
        for item in per_profile.values()
    )
    tx_hits = sum(1 for row in all_tx_rows if row["hit"])
    unanswerable_attempted = sum(
        int((item.get("unanswerable") or {}).get("queries_attempted") or 0)
        for item in per_profile.values()
    )
    configured = next(iter(profiles.values()), {}).get("settings") if profiles else None
    return {
        "method": (
            "Query the local masked Qdrant index with the labelled question text, "
            "top_k, kind-filtered to transactions/documents, workspace-filtered. "
            "The configured retrieval strategy is applied "
            f"({strategy}); the legacy lexical+metadata strategy remains available. "
            "Every returned row is checked against corpus profile maps; any "
            "cross-profile item is counted as a violation. No test-label tuning "
            "is performed by this harness. Failed queries are counted as misses "
            "in recall@10. Unanswerable questions are excluded from recall and "
            "precision denominators and scored only for structural abstention "
            "and false citations (see unanswerable.definition)."
        ),
        "retrieval_strategy": strategy,
        "embedding_provider": getattr(index.embedder, "provider", None),
        "embedding_model": getattr(index.embedder, "model", None),
        "embedding_dim": getattr(index.embedder, "dim", None),
        "collection": getattr(index, "collection", None),
        "cross_profile_violations": len(all_cross_profile),
        "cross_profile_isolation_ok": not all_cross_profile,
        "cross_profile_violation_details": all_cross_profile,
        "config": {
            "top_k": top_k,
            "retrieval_strategy": strategy,
            "embedding_provider": getattr(index.embedder, "provider", None),
            "embedding_model": getattr(index.embedder, "model", None),
            "embedding_dim": getattr(index.embedder, "dim", None),
            "collection": getattr(index, "collection", None),
            "hybrid_semantic_weight": getattr(
                configured, "rag_hybrid_semantic_weight", None
            ),
            "hybrid_lexical_weight": getattr(
                configured, "rag_hybrid_lexical_weight", None
            ),
            "rerank_enabled": getattr(configured, "rag_rerank_enabled", None),
            "rerank_candidates": getattr(configured, "rag_rerank_candidates", None),
            "embedding_batch_size": getattr(
                configured, "rag_embedding_batch_size", None
            ),
            "corpus_manifest_sha256": corpus_manifest_digest(corpus),
        },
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
            else "No evaluated document rows were returned; benchmark workspaces may lack "
            "Document/DocumentChunk rows or retrieval failed. Nothing was fabricated."
        ),
        "document_recall_at_10": aggregate(all_doc_rows, "hit", denominator=doc_attempted or None),
        "document_expected_recall_at_10": aggregate(
            all_doc_rows, "expected_recall", denominator=doc_attempted or None
        ),
        "document_citation_precision": aggregate(all_doc_rows, "citation_precision"),
        "document_queries": len(all_doc_rows),
        "document_queries_attempted": doc_attempted,
        "document_queries_failed": doc_failed,
        "document_coverage_by_doc_kind": _doc_kind_coverage(all_doc_rows),
        "unanswerable": _summarize_unanswerable(
            all_unanswerable_rows, unanswerable_attempted
        ),
        "query_counts": query_counts(questions),
        "breakdowns": {
            "transactions": {
                "by_language": _breakdown(all_tx_rows, "language"),
                "by_question_type": _breakdown(all_tx_rows, "question_type"),
                "by_query_set_origin": _breakdown(all_tx_rows, "query_set_origin"),
            },
            "documents": {
                "by_language": _breakdown(
                    all_doc_rows, "language", include_doc_kinds=True
                ),
                "by_question_type": _breakdown(
                    all_doc_rows, "question_type", include_doc_kinds=True
                ),
                "by_query_set_origin": _breakdown(
                    all_doc_rows, "query_set_origin", include_doc_kinds=True
                ),
            },
            "unanswerable": {
                "by_language": _unanswerable_breakdown(
                    all_unanswerable_rows, "language"
                ),
                "by_question_type": _unanswerable_breakdown(
                    all_unanswerable_rows, "question_type"
                ),
                "by_query_set_origin": _unanswerable_breakdown(
                    all_unanswerable_rows, "query_set_origin"
                ),
            },
        },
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
    strategy: str = HYBRID_RERANK_STRATEGY,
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
                strategy=strategy,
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
