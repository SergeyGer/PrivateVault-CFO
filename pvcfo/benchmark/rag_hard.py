"""Frozen held-out RAG-HARD-01 evaluation helpers.

The evaluator is deterministic and model-free at the decision layer: it calls
the same acceptance gate used by the runtime evidence path and reports the
mandated metrics separately for transactions and documents.  It never asks an
LLM for confidence.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pvcfo.advisor.intents import validate_advice_params
from pvcfo.advisor.local import build_local_answer
from pvcfo.advisor.routing import INTENT_ROUTES, classify_question
from pvcfo.advisor.service import _category_totals, _scenario_results
from pvcfo.benchmark.arms import score_numeric
from pvcfo.benchmark.corpus import load_corpus
from pvcfo.benchmark.harness import _seed_profile
from pvcfo.config import Settings, get_settings
from pvcfo.db.models import Workspace
from pvcfo.ledger.snapshot import build_financial_snapshot
from pvcfo.rag.gate import (
    ABSTENTION_STATUSES,
    STATUS_SUPPORTED,
    retrieve_gated,
)

GATE_ID = "RAG-HARD-01"
RELEASE = "v1.0.0-rc.4"
PRIMARY_PROVIDER = "bge_m3"
THRESHOLDS: dict[str, float] = {
    "transaction_recall_at_10": 0.90,
    "document_recall_at_10": 0.90,
    "transaction_citation_precision": 0.90,
    "document_citation_precision": 0.90,
    "unanswerable_detection_rate": 0.95,
    "false_abstention_rate": 0.05,
    "false_citations_unanswerable": 0.0,
    "cross_profile_violations": 0.0,
    "financial_oracle_agreement": 1.0,
}
THRESHOLD_OPERATORS: dict[str, str] = {
    "transaction_recall_at_10": ">=",
    "document_recall_at_10": ">=",
    "transaction_citation_precision": ">=",
    "document_citation_precision": ">=",
    "unanswerable_detection_rate": ">=",
    "false_abstention_rate": "<=",
    "false_citations_unanswerable": "==",
    "cross_profile_violations": "==",
    "financial_oracle_agreement": ">=",
}


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_frozen_dataset(
    dataset_dir: Path | str = "datasets/synthetic/rag_hard_v1",
    *,
    require_frozen: bool = True,
) -> dict[str, Any]:
    """Load and verify the frozen held-out and expanded-unanswerable sets."""

    directory = Path(dataset_dir)
    if not directory.is_absolute():
        directory = Path(__file__).resolve().parents[2] / directory
    manifest_path = directory / "manifest.json"
    if require_frozen and not manifest_path.is_file():
        raise FileNotFoundError(f"Frozen dataset manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    files = manifest.get("files") or {}
    verified: dict[str, dict[str, Any]] = {}
    for name, meta in files.items():
        path = directory / name
        if not path.is_file():
            raise FileNotFoundError(f"Frozen dataset file missing: {path}")
        actual = file_sha256(path)
        declared = str((meta or {}).get("sha256") or "")
        if declared and actual != declared:
            raise ValueError(f"Frozen dataset hash mismatch for {name}: {actual} != {declared}")
        verified[name] = {"path": str(path), "sha256": actual, "rows": (meta or {}).get("rows")}
    if require_frozen and not manifest.get("frozen_at"):
        raise ValueError("Frozen dataset manifest has no frozen_at timestamp")
    heldout = load_jsonl(directory / "heldout_questions.jsonl")
    expanded = load_jsonl(directory / "expanded_unanswerable_questions.jsonl")
    if require_frozen:
        expected = (manifest.get("files") or {}).get("heldout_questions.jsonl", {})
        if expected.get("rows") is not None and int(expected["rows"]) != len(heldout):
            raise ValueError("Held-out row count differs from frozen manifest")
        expected = (manifest.get("files") or {}).get("expanded_unanswerable_questions.jsonl", {})
        if expected.get("rows") is not None and int(expected["rows"]) != len(expanded):
            raise ValueError("Expanded unanswerable row count differs from frozen manifest")
    return {
        "directory": directory,
        "manifest": manifest,
        "manifest_path": manifest_path,
        "heldout": heldout,
        "expanded_unanswerable": expanded,
        "files": verified,
    }


def source_maps(corpus: Any) -> dict[str, Any]:
    tx_key_to_external: dict[str, str] = {}
    external_to_profile: dict[str, str] = {}
    doc_sha_to_profile: dict[str, str] = {}
    doc_sha_to_key: dict[str, str] = {}
    doc_sha_to_kind: dict[str, str] = {}
    doc_key_to_kind: dict[str, str] = {}
    for tx in corpus.transactions:
        tx_key = str(tx.get("tx_key") or "")
        external = str(tx.get("external_tx_id") or tx_key)
        if tx_key:
            tx_key_to_external[tx_key] = external
        if external:
            external_to_profile[external] = str(tx.get("profile_id"))
    for doc in corpus.documents:
        sha = str(doc.get("sha256") or "")
        key = str(doc.get("doc_key") or "")
        kind = str(doc.get("doc_kind") or "")
        if sha:
            doc_sha_to_profile[sha] = str(doc.get("profile_id"))
            doc_sha_to_key[sha] = key
            doc_sha_to_kind[sha] = kind
        if key:
            doc_key_to_kind[key] = kind
    return {
        "tx_key_to_external": tx_key_to_external,
        "external_to_profile": external_to_profile,
        "doc_sha_to_profile": doc_sha_to_profile,
        "doc_sha_to_key": doc_sha_to_key,
        "doc_sha_to_kind": doc_sha_to_kind,
        "doc_key_to_kind": doc_key_to_kind,
        "document_kinds": {**{sha: kind for sha, kind in doc_sha_to_kind.items()}, **{key: kind for key, kind in doc_key_to_kind.items()}},
    }


def _cross_profile_violations(
    query_profile: str,
    citations: Sequence[Mapping[str, Any]],
    maps: Mapping[str, Any],
) -> list[dict[str, Any]]:
    violations: list[dict[str, Any]] = []
    for item in citations:
        workspace = item.get("workspace_id")
        if workspace and str(workspace) != query_profile:
            violations.append(
                {"reason": "workspace_mismatch", "returned_workspace": str(workspace), "kind": item.get("kind")}
            )
        external = item.get("external_tx_id")
        if external and str(external) in maps["external_to_profile"]:
            if maps["external_to_profile"][str(external)] != query_profile:
                violations.append(
                    {
                        "reason": "transaction_from_other_profile",
                        "kind": item.get("kind"),
                        "profile_id": maps["external_to_profile"][str(external)],
                    }
                )
        sha = item.get("document_sha256")
        if sha and str(sha) in maps["doc_sha_to_profile"]:
            if maps["doc_sha_to_profile"][str(sha)] != query_profile:
                violations.append(
                    {
                        "reason": "document_from_other_profile",
                        "kind": item.get("kind"),
                        "profile_id": maps["doc_sha_to_profile"][str(sha)],
                    }
                )
    return violations


def _precision(expected: set[str], returned: set[str]) -> float:
    if not returned:
        return 0.0
    return len(expected & returned) / len(returned)


def evaluate_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    settings: Settings,
    index: Any,
    vectors: Mapping[str, Sequence[float]],
    maps: Mapping[str, Any],
    top_k: int = 10,
    candidate_top_k: int = 40,
) -> dict[str, Any]:
    """Evaluate one provider on a question set and return raw + summary rows."""

    evaluated: list[dict[str, Any]] = []
    for question in rows:
        qid = str(question.get("qid") or "")
        profile = str(question.get("profile_id") or "")
        text = str(question.get("question") or "")
        expected_tx_keys = {str(key) for key in (question.get("expected_tx_keys") or [])}
        expected_tx = {
            maps["tx_key_to_external"].get(key, key) for key in expected_tx_keys
        }
        expected_docs = {str(key) for key in (question.get("expected_document_keys") or [])}
        vector = vectors.get(text)
        base: dict[str, Any] = {
            "qid": qid,
            "profile_id": profile,
            "answerable": bool(question.get("answerable")),
            "question_type": question.get("question_type"),
            "language": question.get("language"),
            "target_doc_kind": question.get("target_doc_kind"),
            "unanswerable_category": question.get("unanswerable_category"),
            "question": text,
            "expected_tx_count": len(expected_tx),
            "expected_document_count": len(expected_docs),
        }
        if vector is None:
            evaluated.append(
                {
                    **base,
                    "status": "ERROR",
                    "abstained": True,
                    "clarification_required": False,
                    "diagnostics": {"error": "missing_query_vector"},
                    "citations": [],
                    "transaction_citations": [],
                    "document_citations": [],
                    "counts": {"citations": 0, "transactions": 0, "documents": 0},
                    "tx_hit": False,
                    "doc_hit": False,
                    "tx_precision": 0.0,
                    "doc_precision": 0.0,
                    "expected_recall_tx": 0.0,
                    "expected_recall_doc": 0.0,
                    "cross_profile_violations": [],
                    "false_citation": False,
                    "false_abstention": bool(question.get("answerable")),
                    "detected": False,
                    "gate": None,
                }
            )
            continue
        try:
            gate = retrieve_gated(
                text,
                workspace_id=profile,
                settings=settings,
                index=index,
                top_k=top_k,
                candidate_top_k=candidate_top_k,
                document_kinds=maps["document_kinds"],
                query_vector=vector,
            )
        except Exception as exc:  # noqa: BLE001 - recorded honestly as an evaluation failure
            evaluated.append(
                {
                    **base,
                    "status": "ERROR",
                    "abstained": True,
                    "clarification_required": False,
                    "diagnostics": {"error": type(exc).__name__, "message": str(exc)[:240]},
                    "citations": [],
                    "transaction_citations": [],
                    "document_citations": [],
                    "counts": {"citations": 0, "transactions": 0, "documents": 0},
                    "tx_hit": False,
                    "doc_hit": False,
                    "tx_precision": 0.0,
                    "doc_precision": 0.0,
                    "expected_recall_tx": 0.0,
                    "expected_recall_doc": 0.0,
                    "cross_profile_violations": [],
                    "false_citation": False,
                    "false_abstention": bool(question.get("answerable")),
                    "detected": False,
                    "gate": None,
                }
            )
            continue

        citations = list(gate.get("transaction_citations") or []) + list(
            gate.get("document_citations") or []
        )
        returned_tx = {
            str(item.get("external_tx_id"))
            for item in (gate.get("transaction_citations") or [])
            if item.get("external_tx_id")
        }
        returned_docs: set[str] = set()
        for item in gate.get("document_citations") or []:
            sha = str(item.get("document_sha256") or "")
            returned_docs.add(maps["doc_sha_to_key"].get(sha, sha or str(item.get("document_id") or "")))
        tx_hit = bool(expected_tx & returned_tx)
        doc_hit = bool(expected_docs & returned_docs)
        violations = _cross_profile_violations(profile, citations, maps)
        answerable = bool(question.get("answerable"))
        status = str(gate.get("status") or "ERROR")
        citation_count = int((gate.get("counts") or {}).get("citations") or 0)
        false_citation = (not answerable) and citation_count > 0
        detected = (not answerable) and status in ABSTENTION_STATUSES and citation_count == 0
        row = {
            **base,
            "status": status,
            "abstained": bool(gate.get("abstained")),
            "clarification_required": bool(gate.get("clarification_required")),
            "diagnostics": gate.get("diagnostics"),
            "signals": gate.get("signals"),
            "reason": gate.get("reason"),
            "citations": citations,
            "transaction_citations": gate.get("transaction_citations") or [],
            "document_citations": gate.get("document_citations") or [],
            "counts": gate.get("counts") or {},
            "tx_hit": tx_hit,
            "doc_hit": doc_hit,
            "tx_precision": _precision(expected_tx, returned_tx),
            "doc_precision": _precision(expected_docs, returned_docs),
            "expected_recall_tx": (
                len(expected_tx & returned_tx) / len(expected_tx) if expected_tx else 0.0
            ),
            "expected_recall_doc": (
                len(expected_docs & returned_docs) / len(expected_docs) if expected_docs else 0.0
            ),
            "cross_profile_violations": violations,
            "false_citation": false_citation,
            "false_abstention": answerable and status != STATUS_SUPPORTED,
            "detected": detected,
            "gate": gate,
        }
        evaluated.append(row)
    return {"rows": evaluated, "metrics": summarize_rows(evaluated)}


def _answerable_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    answerable = [row for row in rows if row.get("answerable")]
    total = len(answerable)
    if not total:
        return {
            "queries": 0,
            "transaction_recall_at_10": None,
            "document_recall_at_10": None,
            "transaction_citation_precision": None,
            "document_citation_precision": None,
            "false_abstention_rate": None,
            "false_abstentions": 0,
        }
    return {
        "queries": total,
        "transaction_recall_at_10": round(sum(1 for row in answerable if row["tx_hit"]) / total, 6),
        "document_recall_at_10": round(sum(1 for row in answerable if row["doc_hit"]) / total, 6),
        "transaction_expected_recall_at_10": round(
            sum(float(row["expected_recall_tx"]) for row in answerable) / total, 6
        ),
        "document_expected_recall_at_10": round(
            sum(float(row["expected_recall_doc"]) for row in answerable) / total, 6
        ),
        "transaction_citation_precision": round(
            sum(float(row["tx_precision"]) for row in answerable) / total, 6
        ),
        "document_citation_precision": round(
            sum(float(row["doc_precision"]) for row in answerable) / total, 6
        ),
        "false_abstention_rate": round(
            sum(1 for row in answerable if row["false_abstention"]) / total, 6
        ),
        "false_abstentions": sum(1 for row in answerable if row["false_abstention"]),
    }


def _unanswerable_metrics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    unanswerable = [row for row in rows if not row.get("answerable")]
    total = len(unanswerable)
    false_citation_queries = sum(1 for row in unanswerable if row["false_citation"])
    detected = sum(1 for row in unanswerable if row["detected"])
    return {
        "queries": total,
        "detected": detected,
        "detection_rate": round(detected / total, 6) if total else None,
        "false_citations": false_citation_queries,
        "false_citation_rate": round(false_citation_queries / total, 6) if total else None,
        "by_status": dict(sorted(Counter(str(row.get("status")) for row in unanswerable).items())),
    }


def summarize_rows(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    answerable = _answerable_metrics(rows)
    unanswerable = _unanswerable_metrics(rows)
    return {
        "queries": len(rows),
        "answerable": answerable,
        "unanswerable": unanswerable,
        "transaction_recall_at_10": answerable["transaction_recall_at_10"],
        "document_recall_at_10": answerable["document_recall_at_10"],
        "transaction_citation_precision": answerable["transaction_citation_precision"],
        "document_citation_precision": answerable["document_citation_precision"],
        "unanswerable_detection_rate": unanswerable["detection_rate"],
        "false_abstention_rate": answerable["false_abstention_rate"],
        "false_citations_unanswerable": unanswerable["false_citations"],
        "cross_profile_violations": sum(len(row.get("cross_profile_violations") or []) for row in rows),
        "errors": sum(1 for row in rows if row.get("status") == "ERROR"),
        "status_counts": dict(sorted(Counter(str(row.get("status")) for row in rows).items())),
    }


def breakdowns(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    answerable = [row for row in rows if row.get("answerable")]
    unanswerable = [row for row in rows if not row.get("answerable")]

    def group_answerable(key: str) -> dict[str, Any]:
        groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for row in answerable:
            groups[str(row.get(key))].append(row)
        return {name: _answerable_metrics(items) for name, items in sorted(groups.items())}

    def group_unanswerable(key: str) -> dict[str, Any]:
        groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for row in unanswerable:
            groups[str(row.get(key))].append(row)
        return {name: _unanswerable_metrics(items) for name, items in sorted(groups.items())}

    return {
        "answerable_by_language": group_answerable("language"),
        "answerable_by_question_type": group_answerable("question_type"),
        "answerable_by_target_doc_kind": group_answerable("target_doc_kind"),
        "unanswerable_by_language": group_unanswerable("language"),
        "unanswerable_by_category": group_unanswerable("unanswerable_category"),
    }


def evaluate_thresholds(metrics: Mapping[str, Any]) -> dict[str, Any]:
    checks: dict[str, Any] = {}
    for key, threshold in THRESHOLDS.items():
        value = metrics.get(key)
        if value is None:
            ok = False
        elif THRESHOLD_OPERATORS[key] == "<=":
            ok = float(value) <= threshold
        elif THRESHOLD_OPERATORS[key] == "==":
            ok = float(value) == threshold
        else:
            ok = float(value) >= threshold
        checks[key] = {
            "value": value,
            "threshold": threshold,
            "operator": THRESHOLD_OPERATORS[key],
            "ok": bool(ok),
        }
    # All mandatory threshold checks must pass simultaneously.
    status = "PASS" if checks and all(item["ok"] for item in checks.values()) else "FAIL"
    return {"status": status, "checks": checks, "thresholds": dict(THRESHOLDS)}


def financial_oracle_evaluation(
    *,
    base_settings: Settings | None = None,
    profiles: Sequence[str] = ("P09", "P10"),
) -> dict[str, Any]:
    """Run the frozen 120 P09/P10 advisory oracle tasks through local answers."""

    base = base_settings or get_settings()
    corpus = load_corpus(base)
    tasks = [task for task in corpus.tasks(split="test") if str(task.get("profile_id")) in profiles]
    passed = 0
    failures: list[dict[str, Any]] = []
    routing_passed = 0
    per_intent: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "passed": 0})
    with tempfile.TemporaryDirectory(prefix="pvcfo-rag-oracle-") as temp_dir:
        temp_root = Path(temp_dir)
        for profile in profiles:
            info = _seed_profile(
                corpus,
                base,
                temp_root,
                profile,
                "rag-hard-oracle-no-index",
                seed_documents=False,
            )
            session = info["factory"]()
            try:
                workspace = session.get(Workspace, profile)
                if workspace is None:
                    raise RuntimeError(f"Oracle workspace missing: {profile}")
                snapshot = build_financial_snapshot(
                    session,
                    workspace,
                    as_of=info["settings"].as_of,
                    settings=info["settings"],
                )
                for task in tasks:
                    if str(task.get("profile_id")) != profile:
                        continue
                    intent = str(task.get("intent"))
                    params = validate_advice_params(intent, task.get("params") or {})
                    category_totals = (
                        _category_totals(session, info["settings"], workspace, int(params.get("months", 3)))
                        if intent == "spending_summary"
                        else None
                    )
                    scenarios = _scenario_results(snapshot, params, intent, info["settings"])
                    answer = build_local_answer(
                        snapshot,
                        intent,
                        params,
                        settings=info["settings"],
                        category_totals=category_totals,
                        scenario_results=scenarios,
                        evidence=[],
                    )
                    scores = score_numeric(task["expected"], answer)
                    numeric_ok = all(item["passed"] for item in scores)
                    route_ok = (
                        classify_question(task["question"]).get("route") == INTENT_ROUTES[intent]
                    )
                    per_intent[intent]["total"] += 1
                    passed += int(numeric_ok)
                    per_intent[intent]["passed"] += int(numeric_ok)
                    routing_passed += int(route_ok)
                    if not numeric_ok:
                        failures.append(
                            {
                                "task_id": task.get("task_id"),
                                "intent": intent,
                                "failed": [item for item in scores if not item["passed"]],
                            }
                        )
            finally:
                session.close()
                try:
                    info["engine"].dispose()
                except Exception:  # noqa: BLE001
                    pass
    total = len(tasks)
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "tasks_total": total,
        "tasks_passed": passed,
        "agreement": round(passed / total, 6) if total else None,
        "routing_total": total,
        "routing_passed": routing_passed,
        "routing_agreement": round(routing_passed / total, 6) if total else None,
        "per_intent": {key: dict(value) for key, value in sorted(per_intent.items())},
        "failures": failures,
        "definition": "Exact deterministic numeric agreement for the 120 frozen P09/P10 advisory test tasks (60 per profile).",
    }


def old_unanswerable_regression(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    evaluated = [row for row in rows if not row.get("answerable")]
    detected = sum(1 for row in evaluated if row.get("detected"))
    false_citations = sum(1 for row in evaluated if row.get("false_citation"))
    return {
        "source": "datasets/synthetic/retrieval_queries_v2/questions.jsonl",
        "questions_sha256": file_sha256(
            Path(__file__).resolve().parents[2]
            / "datasets/synthetic/retrieval_queries_v2/questions.jsonl"
        ),
        "evaluated": len(evaluated),
        "detected": detected,
        "abstained": sum(1 for row in evaluated if row.get("status") in ABSTENTION_STATUSES),
        "false_citations": false_citations,
        "detection_rate": round(detected / len(evaluated), 6) if evaluated else None,
        "per_question": [
            {
                "qid": row.get("qid"),
                "status": row.get("status"),
                "citation_count": (row.get("counts") or {}).get("citations"),
                "reason": row.get("reason"),
            }
            for row in evaluated
        ],
    }


def build_metrics_payload(
    *,
    provider_results: Mapping[str, Mapping[str, Any]],
    primary_provider: str = PRIMARY_PROVIDER,
    dataset: Mapping[str, Any],
    oracle: Mapping[str, Any] | None,
    commit: str,
    generated_at: str | None = None,
    regression_9: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    primary = dict(provider_results.get(primary_provider) or {})
    primary_metrics = dict(primary.get("metrics") or {})
    if oracle is not None:
        primary_metrics["financial_oracle_agreement"] = oracle.get("agreement")
        primary_metrics["financial_oracle_tasks_passed"] = oracle.get("tasks_passed")
        primary_metrics["financial_oracle_tasks_total"] = oracle.get("tasks_total")
    else:
        primary_metrics["financial_oracle_agreement"] = None
    threshold = evaluate_thresholds(primary_metrics)
    payload = {
        "release": RELEASE,
        "gate_id": GATE_ID,
        "status": threshold["status"],
        "thresholds": threshold["thresholds"],
        "checks": threshold["checks"],
        "metrics": primary_metrics,
        "breakdowns": primary.get("breakdowns") or {},
        "dataset": {
            "dataset_version": (dataset.get("manifest") or {}).get("dataset_version"),
            "manifest_path": str(dataset.get("manifest_path")),
            "manifest_sha256": file_sha256(Path(dataset["manifest_path"]))
            if dataset.get("manifest_path") and Path(dataset["manifest_path"]).is_file()
            else None,
            "frozen_at": (dataset.get("manifest") or {}).get("frozen_at"),
            "files": dataset.get("files") or {},
            "counts": (dataset.get("manifest") or {}).get("counts") or {},
            "corpus_manifest_sha256": ((dataset.get("manifest") or {}).get("provenance") or {}).get(
                "corpus_manifest_sha256"
            ),
            "freeze_manifest": dataset.get("manifest") or {},
        },
        "datasets": dataset.get("manifest") or {},
        "freeze": dataset.get("manifest") or {},
        "providers": {name: dict(result) for name, result in provider_results.items()},
        "primary_provider": primary_provider,
        "expanded_unanswerable": primary.get("expanded_unanswerable") or {},
        "financial_oracle": dict(oracle) if oracle is not None else None,
        "regression_9_questions": dict(regression_9 or {}),
        "generated_at": generated_at or datetime.now(UTC).isoformat(),
        "commit": commit,
        "working_tree": "uncommitted rc.4 working tree" if commit else "unknown",
        "limitations": [
            "The held-out set is authored from frozen corpus labels with fixed templates after the v2 development set; query wording and labels are new, but corpus facts may overlap. This is an authoring-bias limitation, not a held-out tuning run.",
            "BGE-M3 is the approved primary embedder; MiniLM and hashing are retained baselines. The declared PASS/FAIL status is based on the BGE-M3 primary provider.",
            "The gate is deterministic and model-free; it validates relevance score, metadata, source identifiers, workspace/profile isolation and required entities. It does not use LLM confidence.",
            "Financial oracle agreement measures the deterministic local numeric answer path for 120 frozen P09/P10 advisory tasks (60 per profile); evidence-gate integration does not alter numeric computation.",
            "Expanded-unanswerable results are reported separately; the primary mandatory metric uses the frozen held-out set.",
        ],
    }
    return payload
