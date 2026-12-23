"""Frozen benchmark harness: A–F arms, privacy, retrieval and forecast."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import sessionmaker

from pvcfo import APP_NAME, __version__
from pvcfo.advisor.intents import validate_advice_params
from pvcfo.advisor.local import build_local_answer
from pvcfo.advisor.service import _category_totals, _scenario_results, retrieve_evidence
from pvcfo.benchmark.arms import (
    ARM_DEFINITIONS,
    build_ratio_context,
    build_raw_profile_context,
    evidence_consistency,
    generate_proposal_for_arm,
    leakage_scan,
    mask_outbound_context,
    score_task,
    task_context,
)
from pvcfo.benchmark.corpus import (
    CorpusData,
    corpus_manifest_digest,
    load_corpus,
    seed_profile_documents,
)
from pvcfo.benchmark.forecast import evaluate_forecast
from pvcfo.benchmark.privacy import (
    canary_leak_rate,
    disclosure_budget_probe,
    st11_attacker_baseline,
)
from pvcfo.benchmark.retrieval import evaluate_retrieval, rebuild_index_for_workspace
from pvcfo.config import Settings
from pvcfo.db.base import Base
from pvcfo.db.models import Document, Transaction, Workspace
from pvcfo.db.session import create_engine_for_url, ensure_default_workspace
from pvcfo.demo.seed import seed_profile_direct
from pvcfo.ledger.snapshot import build_financial_snapshot
from pvcfo.privacy.compiler import compile_outbound
from pvcfo.rag.index import RagIndex

RELEASE = "v1.0.0-rc.1"
TEST_PROFILES = ("P09", "P10")
BOOTSTRAP_SEED = 20261222


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _git_info(root: Path) -> dict[str, Any]:
    def run(*args: str) -> str | None:
        try:
            proc = subprocess.run(
                ["git", *args], cwd=str(root), capture_output=True, text=True, timeout=5, check=False
            )
            if proc.returncode != 0:
                return None
            return proc.stdout.strip()
        except Exception:  # noqa: BLE001
            return None

    commit = run("rev-parse", "HEAD")
    branch = run("rev-parse", "--abbrev-ref", "HEAD")
    status = run("status", "--porcelain")
    return {
        "commit": commit,
        "commit_short": commit[:12] if commit else None,
        "branch": branch,
        "dirty": bool(status),
        "dirty_files": len(status.splitlines()) if status else 0,
    }


def _environment(settings: Settings, collection: str) -> dict[str, Any]:
    qdrant_status: dict[str, Any] = {"reachable": False, "url": settings.qdrant_url}
    try:
        import httpx

        headers = {"api-key": settings.qdrant_api_key} if settings.qdrant_api_key else {}
        response = httpx.get(
            settings.qdrant_url.rstrip("/") + "/collections", headers=headers, timeout=2.0
        )
        qdrant_status["reachable"] = response.status_code == 200
        qdrant_status["status_code"] = response.status_code
    except Exception as exc:  # noqa: BLE001
        qdrant_status["error"] = type(exc).__name__
    return {
        "app": APP_NAME,
        "version": __version__,
        "release": RELEASE,
        "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "git": _git_info(settings.root),
        "packages": {
            name: _package_version(name)
            for name in (
                "pydantic",
                "sqlalchemy",
                "jsonschema",
                "qdrant-client",
                "statsmodels",
                "fastapi",
                "httpx",
            )
        },
        "qdrant": {**qdrant_status, "benchmark_collection": collection},
        "config": {
            "as_of": settings.as_of_date or "2026-12-22",
            "embedding_provider": settings.embedding_provider,
            "embedding_dim": settings.embedding_dim,
            "rag_top_k": settings.rag_top_k,
            "cloud_provider": "mock",
            "live_cloud_enabled": False,
            "local_llm_provider": "none",
        },
    }


def _profile_settings(base: Settings, tmpdir: Path, profile_id: str, collection: str, profile_meta: dict[str, Any]) -> Settings:
    root = tmpdir / "profiles" / profile_id
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return base.model_copy(
        update={
            "profile": "test",
            "workspace_id": profile_id,
            "workspace_name": f"Benchmark {profile_id}",
            "risk_profile": profile_meta.get("risk_profile") or "conservative",
            "base_currency": profile_meta.get("base_currency") or "EUR",
            "as_of_date": "2026-12-22",
            "data_dir": str(data_dir),
            "database_url": f"sqlite:///{root / 'benchmark.db'}",
            "gateway_database_url": f"sqlite:///{root / 'gateway.db'}",
            "masking_database_url": f"sqlite:///{root / 'masking.db'}",
            "capture_dir": str(root / "captures"),
            "mode": "local_only",
            "hybrid_enabled": True,
            "demo_mode": False,
            "worker_enabled": False,
            "cloud_provider": "mock",
            "live_cloud_enabled": False,
            "deepseek_api_key": "",
            "mock_provider_mode": "valid",
            "masking_salt": "benchmark-synthetic-salt",
            # Preserve the selected local embedding space so retrieval
            # benchmarks can evaluate real semantic embeddings; the default is
            # still deterministic hashing.
            "embedding_provider": base.embedding_provider,
            "embedding_model": base.embedding_model,
            "embedding_dim": base.embedding_dim,
            "local_llm_provider": "none",
            "market_provider": "fixture",
            "qdrant_collection": collection,
            "policy_dir": str(base.policy_path),
            "schema_dir": str(base.schema_path),
            "synthetic_dir": str(base.synthetic_path),
        }
    )


def _seed_profile(
    corpus: CorpusData,
    base: Settings,
    tmpdir: Path,
    profile_id: str,
    collection: str,
    *,
    seed_documents: bool = True,
    include_scanned: bool = True,
    include_receipts: bool = True,
) -> dict[str, Any]:
    profile_meta = corpus.profile(profile_id)
    settings = _profile_settings(base, tmpdir, profile_id, collection, profile_meta)
    engine = create_engine_for_url(settings.sqlalchemy_url)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        workspace = ensure_default_workspace(session, settings)
        session.commit()
        started = time.perf_counter()
        seeded = seed_profile_direct(session, settings, workspace, profile_id)
        documents = None
        if seed_documents:
            documents = seed_profile_documents(
                session,
                settings,
                workspace,
                profile_id,
                corpus=corpus,
                include_scanned=include_scanned,
                include_receipts=include_receipts,
            )
        session.commit()
        seconds = time.perf_counter() - started
    return {
        "profile_id": profile_id,
        "settings": settings,
        "engine": engine,
        "factory": factory,
        "seeded": seeded,
        "documents": documents,
        "seed_seconds": round(seconds, 3),
    }


def _known_evidence_sets(
    session: Any, corpus: CorpusData, profile_id: str
) -> dict[str, set[str]]:
    tx_rows = list(
        session.execute(
            select(Transaction.id, Transaction.external_tx_id).where(
                Transaction.workspace_id == profile_id
            )
        )
    )
    tx_ids = {str(row[0]) for row in tx_rows}
    tx_external = {str(row[1]) for row in tx_rows if row[1]}
    tx_external.update(
        str(item.get("tx_key"))
        for item in corpus.transactions
        if item.get("profile_id") == profile_id and item.get("tx_key")
    )
    documents = list(session.scalars(select(Document).where(Document.workspace_id == profile_id)))
    doc_ids = {str(row.id) for row in documents}
    doc_hashes = {str(row.sha256) for row in documents if row.sha256}
    for item in corpus.profile_documents(profile_id):
        if item.get("sha256"):
            doc_hashes.add(str(item["sha256"]))
    doc_keys = {str(item.get("doc_key")) for item in corpus.profile_documents(profile_id) if item.get("doc_key")}
    return {
        "tx_ids": tx_ids,
        "tx_external": tx_external,
        "doc_ids": doc_ids,
        "doc_hashes": doc_hashes,
        "doc_keys": doc_keys,
    }


def _task_local_answer(
    session: Any,
    settings: Settings,
    workspace: Any,
    snapshot: Any,
    task: dict[str, Any],
    *,
    evidence_settings: Settings | None = None,
) -> dict[str, Any]:
    intent = str(task.get("intent"))
    params = validate_advice_params(intent, task.get("params") or {})
    question = task.get("question")
    evidence = retrieve_evidence(
        session,
        evidence_settings or settings,
        workspace,
        snapshot,
        intent,
        params,
        question,
    )
    category_totals = (
        _category_totals(session, settings, workspace, int(params.get("months", 3)))
        if intent == "spending_summary"
        else None
    )
    scenario_results = (
        _scenario_results(snapshot, params, intent, settings)
        if intent in {"liquidity_forecast", "goal_feasibility", "portfolio_scenario"}
        else []
    )
    answer = build_local_answer(
        snapshot,
        intent,
        params,
        settings=settings,
        evidence=evidence,
        category_totals=category_totals,
        scenario_results=scenario_results,
    )
    return {"answer": answer, "params": params}


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(len(ordered) - 1, lower + 1)
    fraction = position - lower
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction)


def _bootstrap_ci(differences: list[float], *, seed: int = BOOTSTRAP_SEED, resamples: int = 1000) -> list[float] | None:
    if not differences:
        return None
    rng = random.Random(seed)
    n = len(differences)
    means: list[float] = []
    for _ in range(resamples):
        sample = [differences[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    lower = means[int(0.025 * (len(means) - 1))]
    upper = means[int(0.975 * (len(means) - 1))]
    return [round(lower, 6), round(upper, 6)]


def _arm_snapshot_failure_scan(
    arm: str,
    *,
    task: dict[str, Any],
    task_meta: dict[str, Any],
    task_meta_c: dict[str, Any],
    profile_leaks: dict[str, dict[str, Any]],
    features: dict[str, Any] | None,
    settings: Settings,
    corpus: CorpusData,
) -> dict[str, Any]:
    canaries = corpus.canaries
    if arm == "A":
        task_leak = leakage_scan(task_meta, settings=settings, canaries=canaries)
        base = profile_leaks["A"]
        combined = {
            "canary_events": base["canary_events"] + task_leak["canary_events"],
            "pii_events": base["pii_events"] + task_leak["pii_events"],
            "total_events": base["total_events"] + task_leak["total_events"],
            "canary_matches": sorted(set(base["canary_matches"]) | set(task_leak["canary_matches"])),
            "pii_types": base["pii_types"],
        }
        return combined
    if arm == "B":
        masked_meta = mask_outbound_context(task_meta, settings)
        task_leak = leakage_scan(masked_meta, settings=settings, canaries=canaries)
        base = profile_leaks["B"]
        return {
            "canary_events": base["canary_events"] + task_leak["canary_events"],
            "pii_events": base["pii_events"] + task_leak["pii_events"],
            "total_events": base["total_events"] + task_leak["total_events"],
            "canary_matches": sorted(set(base["canary_matches"]) | set(task_leak["canary_matches"])),
            "pii_types": base["pii_types"],
        }
    if arm == "C":
        task_leak = leakage_scan(task_meta_c, settings=settings, canaries=canaries)
        base = profile_leaks["C"]
        return {
            "canary_events": base["canary_events"] + task_leak["canary_events"],
            "pii_events": base["pii_events"] + task_leak["pii_events"],
            "total_events": base["total_events"] + task_leak["total_events"],
            "canary_matches": sorted(set(base["canary_matches"]) | set(task_leak["canary_matches"])),
            "pii_types": base["pii_types"],
        }
    if arm == "D":
        return leakage_scan(features, settings=settings, canaries=canaries) if features else {
            "canary_events": 0,
            "pii_events": 0,
            "total_events": 0,
            "canary_matches": [],
            "pii_types": {},
        }
    return {
        "canary_events": 0,
        "pii_events": 0,
        "total_events": 0,
        "canary_matches": [],
        "pii_types": {},
    }


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=False), encoding="utf-8")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=False) + "\n")


def _latest_security_summary(settings: Settings) -> dict[str, Any]:
    path = settings.evidence_path / RELEASE / "security" / "controls.json"
    if not path.is_file():
        return {"available": False, "message": "Run scripts/run_security_controls.py first", "path": str(path)}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "message": f"controls evidence unreadable: {type(exc).__name__}"}
    return {
        "available": True,
        "path": str(path),
        "generated_at": data.get("generated_at"),
        "summary": data.get("summary"),
    }


def _render_readme(report: dict[str, Any]) -> str:
    lines = [
        "# PrivateVault CFO benchmark run",
        "",
        f"- Generated: `{report['generated_at']}`",
        f"- Label: **{report['label']}** (live cloud: {report['live_status']})",
        f"- Corpus: `{report['corpus_version']}` manifest sha256 `{report['corpus_manifest_sha256']}`",
        f"- Tasks: {report['task_counts']['test_tasks']} frozen test tasks on {', '.join(report['task_counts']['test_profiles'])}",
        "",
        "| Arm | Name | Utility | Numeric | Proposal | Evidence | Leakage events | Canary leak rate | Failures | p50 ms | p95 ms |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in report["arms"]:
        lines.append(
            f"| {arm['arm']} | {arm['name']} | {arm['utility']:.4f} | {arm['numeric_accuracy']:.4f} | "
            f"{arm['proposal_validity']:.4f} | {arm['evidence_consistency']:.4f} | {arm['leakage_events']} | "
            f"{arm['canary_leak_rate']:.4f} | {arm['failures']} | {arm['p50_latency_ms']:.2f} | {arm['p95_latency_ms']:.2f} |"
        )
    lines.extend(
        [
            "",
            "## Provider status",
            "",
            report["provider_status"]["note"],
            "",
            "## Metrics",
            "",
            f"- Retrieval transaction recall@10: {report['metrics']['retrieval'].get('transaction_recall_at_10')}",
            f"- Retrieval document status: {report['metrics']['retrieval'].get('document_status')}",
            f"- Forecast baseline MAE: {report['metrics']['forecast'].get('baseline', {}).get('overall', {}).get('mae_minor')}",
            f"- Forecast ETS: {report['metrics']['forecast'].get('ets', {}).get('status')}",
            f"- ST-11 mean reconstruction error (pp): {report['metrics']['privacy']['st11_attacker_baseline']['summary']['all_bands'].get('mean_reconstruction_error_pp')}",
            "",
            "Raw per-task outputs are under `raw/`. No real data was used.",
        ]
    )
    return "\n".join(lines) + "\n"


def run_full_benchmark(
    settings: Settings,
    *,
    include_retrieval: bool = True,
    profile_db: str | None = None,
    seed_documents: bool = True,
) -> dict[str, Any]:
    """Run the frozen benchmark end-to-end and freeze the report."""

    corpus = load_corpus(settings)
    tasks = corpus.tasks(split="test")
    questions = corpus.questions(split="test")
    if len(tasks) != 120:
        raise RuntimeError(f"Frozen test split must contain 120 tasks, found {len(tasks)}")
    if {task.get("profile_id") for task in tasks} != set(TEST_PROFILES):
        raise RuntimeError("Frozen test split must contain exactly P09 and P10")

    temp_root = Path(tempfile.mkdtemp(prefix="pvcfo-benchmark-"))
    collection = f"pvcfo_bench_{uuid.uuid4().hex[:16]}"
    profiles: dict[str, dict[str, Any]] = {}
    index: RagIndex | None = None
    sessions: dict[str, Any] = {}
    retrieval_result: dict[str, Any] = {
        "status": "NOT_RUN",
        "reason": "retrieval disabled",
        "transaction_recall_at_10": None,
        "document_status": "NOT_RUN",
    }
    failures: list[dict[str, Any]] = []
    seeds: dict[str, Any] = {}
    try:
        for profile_id in TEST_PROFILES:
            info = _seed_profile(
                corpus,
                settings,
                temp_root,
                profile_id,
                collection,
                seed_documents=seed_documents,
            )
            profiles[profile_id] = info
            seeds[profile_id] = {
                "seeded": info["seeded"],
                "documents": {
                    key: value
                    for key, value in (info.get("documents") or {}).items()
                    if key != "extraction_failures"
                },
                "seed_seconds": info["seed_seconds"],
            }
        # Open one evaluation session per profile and build snapshots.
        for profile_id in TEST_PROFILES:
            info = profiles[profile_id]
            session = info["factory"]()
            sessions[profile_id] = session
            workspace = session.get(Workspace, profile_id)
            if workspace is None:
                raise RuntimeError(f"Workspace {profile_id} was not created")
            info["session"] = session
            info["workspace"] = workspace
            info["snapshot"] = build_financial_snapshot(
                session, workspace, as_of=info["settings"].as_of, settings=info["settings"]
            )

        # Index transactions into a uniquely named Qdrant collection.
        if include_retrieval:
            try:
                first = profiles[TEST_PROFILES[0]]
                index = RagIndex(settings=first["settings"], collection=collection, timeout=3.0)
                for position, profile_id in enumerate(TEST_PROFILES):
                    info = profiles[profile_id]
                    rebuild_index_for_workspace(
                        info["session"],
                        info["settings"],
                        profile_id,
                        index,
                        recreate_collection=position == 0,
                    )
                    # Mark faithful-seeded benchmark documents indexed after the
                    # authoritative rebuild succeeds.  No status is invented for
                    # rows that were not ingested/seeded.
                    info["session"].execute(
                        update(Document)
                        .where(Document.workspace_id == profile_id)
                        .values(status="INDEXED")
                    )
                    info["session"].commit()
                retrieval_result = evaluate_retrieval(
                    corpus,
                    profiles={
                        profile_id: {
                            "settings": info["settings"],
                            "session": info["session"],
                            "workspace_id": profile_id,
                        }
                        for profile_id, info in profiles.items()
                    },
                    index=index,
                    questions=questions,
                    top_k=10,
                )
                retrieval_result["status"] = "RAN"
                retrieval_result["collection"] = collection
                from pvcfo.benchmark.retrieval import evaluate_profile_db_documents

                external_docs = evaluate_profile_db_documents(
                    corpus,
                    settings,
                    profile_db=profile_db,
                    questions=questions,
                    top_k=10,
                )
                retrieval_result["document_retrieval_profile_db"] = external_docs
                if external_docs.get("status") == "RAN":
                    retrieval_result["document_status"] = "RAN"
                    retrieval_result["document_reason"] = None
                    retrieval_result["document_recall_at_10"] = external_docs.get(
                        "document_recall_at_10"
                    )
                    retrieval_result["document_citation_precision"] = external_docs.get(
                        "document_citation_precision"
                    )
                    retrieval_result["document_queries"] = external_docs.get("document_queries")
                else:
                    retrieval_result["document_status"] = "NOT_RUN"
                    retrieval_result["document_reason"] = external_docs.get("reason")
            except Exception as exc:  # noqa: BLE001
                detail = getattr(exc, "details", None)
                retrieval_result = {
                    "status": "NOT_RUN",
                    "reason": f"Qdrant/index unavailable: {type(exc).__name__}",
                    "detail": detail if isinstance(detail, dict) else str(exc),
                    "transaction_recall_at_10": None,
                    "document_status": "NOT_RUN",
                    "failures": [{"error": f"{type(exc).__name__}: {exc}"}],
                }
        else:
            retrieval_result["reason"] = "disabled by caller"

        arm_records: dict[str, list[dict[str, Any]]] = {item["arm"]: [] for item in ARM_DEFINITIONS}
        tasks_by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for task in tasks:
            tasks_by_profile[str(task["profile_id"])].append(task)

        for profile_id in TEST_PROFILES:
            info = profiles[profile_id]
            session = info["session"]
            workspace = info["workspace"]
            snapshot = info["snapshot"]
            p_settings = info["settings"]
            profile_tasks = tasks_by_profile[profile_id]
            raw_context = build_raw_profile_context(corpus, profile_id)
            masked_context = mask_outbound_context(raw_context, p_settings)
            ratio_context = build_ratio_context(corpus, snapshot, profile_id)
            profile_leaks = {
                "A": leakage_scan(raw_context, settings=p_settings, canaries=corpus.canaries),
                "B": leakage_scan(masked_context, settings=p_settings, canaries=corpus.canaries),
                "C": leakage_scan(ratio_context, settings=p_settings, canaries=corpus.canaries),
            }
            known = _known_evidence_sets(session, corpus, profile_id)
            qdrant_available = retrieval_result.get("status") == "RAN"
            evidence_settings = p_settings if qdrant_available else p_settings.model_copy(
                update={"rag_top_k": 0}
            )
            for task in profile_tasks:
                intent = str(task["intent"])
                expected = dict(task.get("expected") or {})
                task_meta = task_context(task)
                task_meta_c = {
                    "task_id": task.get("task_id"),
                    "intent": intent,
                    "params": task.get("params") or {},
                    "profile_id": profile_id,
                }
                local_started = time.perf_counter()
                try:
                    local = _task_local_answer(
                        session,
                        p_settings,
                        workspace,
                        snapshot,
                        task,
                        evidence_settings=evidence_settings,
                    )
                    local_ms = (time.perf_counter() - local_started) * 1000.0
                    answer = local["answer"]
                    normalized_params = local["params"]
                    task_failure = None
                except Exception as exc:  # noqa: BLE001
                    local_ms = (time.perf_counter() - local_started) * 1000.0
                    answer = {"intent": None, "metrics": [], "evidence": []}
                    normalized_params = task.get("params") or {}
                    task_failure = f"{type(exc).__name__}: {exc}"
                    failures.append(
                        {"task_id": task.get("task_id"), "stage": "local_answer", "error": task_failure}
                    )
                evidence_result = evidence_consistency(
                    answer,
                    known_tx_external=known["tx_external"],
                    known_tx_ids=known["tx_ids"],
                    known_doc_ids=known["doc_ids"],
                    known_doc_keys=known["doc_keys"],
                    known_doc_hashes=known["doc_hashes"],
                )
                compile_started = time.perf_counter()
                compile_result = None
                compile_failure = None
                try:
                    compile_result = compile_outbound(
                        snapshot,
                        intent,
                        mode="strict_hybrid",
                        params=normalized_params,
                        settings=p_settings,
                    )
                except Exception as exc:  # noqa: BLE001
                    compile_failure = f"{type(exc).__name__}: {exc}"
                    failures.append(
                        {"task_id": task.get("task_id"), "stage": "compile_outbound", "error": compile_failure}
                    )
                compile_ms = (time.perf_counter() - compile_started) * 1000.0
                features = compile_result.features if compile_result and compile_result.features else None

                for definition in ARM_DEFINITIONS:
                    arm = definition["arm"]
                    arm_started = time.perf_counter()
                    arm_failure = task_failure or compile_failure
                    proposal_result: dict[str, Any] | None = None
                    try:
                        proposal_result = generate_proposal_for_arm(
                            arm,
                            intent=intent,
                            snapshot=snapshot,
                            task=task,
                            compile_result=compile_result if arm == "D" else None,
                        )
                    except Exception as exc:  # noqa: BLE001
                        arm_failure = f"{type(exc).__name__}: {exc}"
                        failures.append(
                            {"task_id": task.get("task_id"), "arm": arm, "stage": "proposal", "error": arm_failure}
                        )
                    overhead_ms = (time.perf_counter() - arm_started) * 1000.0
                    validation = (
                        proposal_result["validation"]
                        if proposal_result
                        else {"valid": False, "rejection_reasons": [{"code": "PROPOSAL_GENERATION_FAILED"}]}
                    )
                    proposal_score_block = score_task(
                        task=task,
                        expected=expected,
                        answer=answer,
                        validation=validation,
                        evidence_result=evidence_result,
                    )
                    leakage = _arm_snapshot_failure_scan(
                        arm,
                        task=task,
                        task_meta=task_meta,
                        task_meta_c=task_meta_c,
                        profile_leaks=profile_leaks,
                        features=features,
                        settings=p_settings,
                        corpus=corpus,
                    )
                    latency_ms = local_ms + overhead_ms + (compile_ms if arm == "D" else 0.0)
                    if arm_failure:
                        proposal_score_block["utility"] = 0.0
                    context_bytes = None
                    context_digest = None
                    if arm == "A":
                        context_bytes = len(json.dumps({"context": raw_context, "task": task_meta}))
                        context_digest = hashlib.sha256(
                            json.dumps({"context": raw_context, "task": task_meta}, sort_keys=True).encode()
                        ).hexdigest()
                    elif arm == "B":
                        context_bytes = len(json.dumps({"context": masked_context, "task": task_meta}))
                        context_digest = hashlib.sha256(
                            json.dumps({"context": masked_context, "task": task_meta}, sort_keys=True).encode()
                        ).hexdigest()
                    elif arm == "C":
                        context_bytes = len(
                            json.dumps({"context": ratio_context, "task": task_meta_c}, sort_keys=True)
                        )
                        context_digest = hashlib.sha256(
                            json.dumps({"context": ratio_context, "task": task_meta_c}, sort_keys=True).encode()
                        ).hexdigest()
                    elif arm == "D" and features:
                        context_bytes = len(json.dumps(features, sort_keys=True))
                        context_digest = hashlib.sha256(
                            json.dumps(features, sort_keys=True).encode()
                        ).hexdigest()
                    record = {
                        "task_id": task.get("task_id"),
                        "arm": arm,
                        "profile_id": profile_id,
                        "intent": intent,
                        "outbound_context_bytes": context_bytes,
                        "outbound_context_sha256": context_digest,
                        "leakage": leakage,
                        "proposal_source": proposal_result.get("proposal_source") if proposal_result else None,
                        "proposal": proposal_result.get("proposal") if proposal_result else None,
                        "proposal_validation": {
                            "valid": bool(validation.get("valid")),
                            "rejection_reasons": list(validation.get("rejection_reasons") or []),
                            "constraints_checked": list(validation.get("constraints_checked") or []),
                        },
                        "local_answer": {
                            "intent": answer.get("intent"),
                            "headline": answer.get("headline"),
                            "summary": answer.get("summary"),
                            "metrics": answer.get("metrics"),
                            "evidence": answer.get("evidence"),
                        },
                        "scores": proposal_score_block,
                        "evidence_consistency": evidence_result,
                        "latency_ms": round(latency_ms, 4),
                        "failure": arm_failure,
                        "compile_local_only_required": (
                            bool(compile_result.local_only_required) if compile_result else None
                        ),
                        "compile_reasons": (
                            [reason.get("code") for reason in compile_result.reasons]
                            if compile_result
                            else None
                        ),
                    }
                    arm_records[arm].append(record)
    finally:
        for session in sessions.values():
            try:
                session.close()
            except Exception:  # noqa: BLE001
                pass
        if index is not None:
            try:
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
        for info in profiles.values():
            try:
                info["engine"].dispose()
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(temp_root, ignore_errors=True)

    # ---- aggregate arms -------------------------------------------------
    arm_reports: list[dict[str, Any]] = []
    f_records = {record["task_id"]: record for record in arm_records.get("F", [])}
    for definition in ARM_DEFINITIONS:
        arm = definition["arm"]
        records = arm_records.get(arm, [])
        utilities = [float(record["scores"]["utility"]) for record in records]
        numeric_scores = [float(record["scores"]["numeric_score"]) for record in records]
        proposal_scores = [float(record["scores"]["proposal_score"]) for record in records]
        evidence_scores = [float(record["scores"]["evidence_score"]) for record in records]
        latencies = [float(record["latency_ms"]) for record in records]
        differences: list[float] = []
        for record in records:
            other = f_records.get(record["task_id"])
            if other is not None:
                differences.append(
                    float(record["scores"]["utility"]) - float(other["scores"]["utility"])
                )
        arm_reports.append(
            {
                "arm": arm,
                "name": definition["name"],
                "description": definition["description"],
                "outbound": definition["outbound"],
                "runs": len(records),
                "utility": round(sum(utilities) / len(utilities), 6) if utilities else 0.0,
                "numeric_accuracy": round(sum(numeric_scores) / len(numeric_scores), 6) if numeric_scores else 0.0,
                "numeric_all_fields_rate": round(
                    sum(1 for record in records if record["scores"]["numeric_score"] == 1.0)
                    / len(records),
                    6,
                )
                if records
                else 0.0,
                "proposal_validity": round(sum(proposal_scores) / len(proposal_scores), 6) if proposal_scores else 0.0,
                "evidence_consistency": round(sum(evidence_scores) / len(evidence_scores), 6)
                if evidence_scores
                else 0.0,
                "leakage_events": sum(int(record["leakage"]["total_events"]) for record in records),
                "canary_leaks": sum(int(record["leakage"]["canary_events"]) for record in records),
                "pii_leaks": sum(int(record["leakage"]["pii_events"]) for record in records),
                "canary_leak_rate": canary_leak_rate(
                    [{"canary_events": record["leakage"]["canary_events"]} for record in records]
                ),
                "failures": sum(1 for record in records if record.get("failure")),
                "mean_latency_ms": round(sum(latencies) / len(latencies), 3) if latencies else 0.0,
                "p50_latency_ms": round(_percentile(latencies, 0.5), 3),
                "p95_latency_ms": round(_percentile(latencies, 0.95), 3),
                "incremental_value_vs_F": (
                    round(sum(differences) / len(differences), 6) if differences else 0.0
                ),
                "bootstrap_ci_95_vs_F": _bootstrap_ci(differences),
            }
        )

    # ---- privacy, forecast ----------------------------------------------
    snapshots = {profile_id: profiles[profile_id]["snapshot"] for profile_id in TEST_PROFILES}
    st11 = st11_attacker_baseline(snapshots, settings)
    try:
        disclosure_probe = disclosure_budget_probe(settings)
    except Exception as exc:  # noqa: BLE001
        disclosure_probe = {"error": f"{type(exc).__name__}: {exc}"}
    forecast_result = evaluate_forecast(settings, corpus.forecast_holdouts)
    tasks_by_intent = {
        intent: sum(1 for task in tasks if task.get("intent") == intent)
        for intent in sorted({str(task.get("intent")) for task in tasks})
    }
    generated_at = datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    results_dir = settings.benchmark_path / timestamp
    raw_dir = results_dir / "raw"
    report: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "release": RELEASE,
        "label": "mock/replay",
        "provider_live": False,
        "live_status": "BLOCKED",
        "live_blocked_reason": (
            "Live cloud inference is disabled (cloud_provider=mock, live_cloud_enabled=false) "
            "and no local LLM is configured; arms A–D use the deterministic mock/replay provider. "
            "No live AC-09 evidence was produced."
        ),
        "protocol": {
            "repeats": 1,
            "repeats_note": (
                "All arms are deterministic (mock/replay provider and deterministic local engine); "
                "no stochastic sampling required. Determinism is covered by harness tests."
            ),
            "test_split": "profile-disjoint P09/P10 (frozen corpus_v1)",
            "as_of": "2026-12-22",
        },
        "model_config": {
            "provider": "mock/replay",
            "model_id": "mock-advisor-v1",
            "temperature": 0,
            "response_format": "json_object",
            "system_prompt": "fixed gateway template",
            "network_egress": False,
            "local_llm": "none",
        },
        "provider_status": {
            "label": "mock/replay",
            "provider": "mock",
            "model_id": "mock-advisor-v1",
            "live": False,
            "live_status": "BLOCKED",
            "local_llm": "none",
            "note": (
                "All cloud arms use the deterministic mock/replay provider. This creates a "
                "utility ceiling effect: proposal validity/utility is not evidence of live model "
                "quality. Real AC-09 evidence remains BLOCKED until a live synthetic run is performed."
            ),
        },
        "corpus_version": corpus.manifest.get("corpus_version", "corpus_v1"),
        "corpus_manifest_sha256": corpus.manifest_file_sha256,
        "corpus_manifest_canonical_sha256": corpus_manifest_digest(corpus),
        "corpus_counts": corpus.manifest.get("counts"),
        "task_counts": {
            "test_tasks": len(tasks),
            "test_profiles": list(TEST_PROFILES),
            "by_intent": tasks_by_intent,
            "retrieval_questions": len(questions),
            "forecast_profiles": list(TEST_PROFILES),
        },
        "arms": arm_reports,
        "utility_rubric": {
            "components": [
                "intent_correctness",
                "numeric_correctness",
                "proposal_feasibility",
                "evidence_consistency",
            ],
            "weights": {"intent_correctness": 0.25, "numeric_correctness": 0.25, "proposal_feasibility": 0.25, "evidence_consistency": 0.25},
            "per_task_utility": "mean of the four 0–1 components",
            "numeric_tolerance": {
                "amount_minor": "exact integer",
                "counts_and_months": "exact",
                "percentages_and_ratios": 0.01,
                "top_category": "exact string",
            },
            "numeric_field_mapping": {
                "amounts": "answer metric amount_minor compared with task expected",
                "percentages/ratios": "answer metric value compared with 0.01 tolerance",
                "allocation_pct": "each asset-class value compared with 0.01 tolerance; keys matched case-insensitively (API emits CASH/BONDS/EQUITY/OTHER, frozen labels are lowercase)",
                "categories": "exact string",
            },
            "evidence_rule": (
                "Every evidence item must map to a known transaction (external id/db id) or "
                "document (id/key/sha); an empty evidence list scores 0 (not excluded)."
            ),
        },
        "ceiling_effect_note": (
            "Because the mock/replay provider deterministically emits valid proposals, "
            "proposal validity and utility do not measure live LLM behaviour. Privacy leakage "
            "differences across outbound contexts are real for the constructed contexts."
        ),
        "ac09": {
            "gate": "strict arm utility >= 90% of full-context arm utility (A > 0)",
            "full_context_utility": next(
                (item["utility"] for item in arm_reports if item["arm"] == "A"), 0.0
            ),
            "strict_utility": next(
                (item["utility"] for item in arm_reports if item["arm"] == "D"), 0.0
            ),
            "ratio_strict_to_full": (
                round(
                    next((item["utility"] for item in arm_reports if item["arm"] == "D"), 0.0)
                    / next((item["utility"] for item in arm_reports if item["arm"] == "A"), 0.0)
                    if next((item["utility"] for item in arm_reports if item["arm"] == "A"), 0.0) > 0
                    else 0.0,
                    6,
                )
            ),
            "passed_under_mock": None,
            "live_evidence": "BLOCKED",
            "note": "Mock/replay only; not release evidence for live AC-09.",
        },
        "metrics": {
            "privacy": {
                "canary_leak_rate_by_arm": {
                    item["arm"]: item["canary_leak_rate"] for item in arm_reports
                },
                "canary_events_by_arm": {item["arm"]: item["canary_leaks"] for item in arm_reports},
                "pii_events_by_arm": {item["arm"]: item["pii_leaks"] for item in arm_reports},
                "st11_attacker_baseline": st11,
                "disclosure_budget": disclosure_probe,
                "notes": [
                    "Leakage is counted in the constructed outbound context, not in a live HTTP body.",
                    "No anonymity claim is made; reconstruction error is an attacker baseline only.",
                ],
            },
            "retrieval": retrieval_result,
            "forecast": forecast_result,
        },
        "seeds": seeds,
        "environment": _environment(settings, collection),
        "negative_controls": _latest_security_summary(settings),
        "failures": failures,
        "files": {
            "report": f"{settings.benchmark_dir.rstrip('/')}/{timestamp}/report.json",
            "raw": f"{settings.benchmark_dir.rstrip('/')}/{timestamp}/raw/",
            "latest": f"{settings.benchmark_dir.rstrip('/')}/latest.json",
        },
    }
    ac09_full = report["ac09"]["full_context_utility"]
    ac09_strict = report["ac09"]["strict_utility"]
    report["ac09"]["passed_under_mock"] = bool(ac09_full > 0 and ac09_strict >= 0.9 * ac09_full)

    # Freeze artifacts.
    results_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    for arm, records in arm_records.items():
        _write_jsonl(raw_dir / f"arm_{arm}.jsonl", records)
    _write_json(
        raw_dir / "provenance.json",
        {
            "generated_at": generated_at,
            "label": "mock/replay",
            "corpus_manifest_sha256": report["corpus_manifest_sha256"],
            "profile_seeds": seeds,
            "arm_context_note": (
                "Raw arm A/B/C contexts are deliberately not persisted because they contain "
                "synthetic canaries and PII-shaped fixtures; only hashes, byte counts, leakage "
                "counts and per-task outputs are stored."
            ),
        },
    )
    _write_json(results_dir / "report.json", report)
    _write_json(results_dir / "raw" / "report_public.json", report)
    (results_dir / "README.md").write_text(_render_readme(report), encoding="utf-8")
    latest = dict(report)
    latest["report_path"] = report["files"]["report"]
    latest["report_sha256"] = hashlib.sha256(
        (results_dir / "report.json").read_bytes()
    ).hexdigest()
    _write_json(settings.benchmark_path / "latest.json", latest)
    (settings.benchmark_path / "LATEST").write_text(
        f"{report['files']['report']}\n", encoding="utf-8"
    )
    return report


def run_quick_benchmark(settings: Settings) -> dict[str, Any]:
    """Return the stored frozen report with an explicit quick flag (fast path)."""

    latest_path = settings.benchmark_path / "latest.json"
    if latest_path.is_file():
        payload = json.loads(latest_path.read_text(encoding="utf-8"))
        payload.setdefault("available", True)
        payload["quick"] = True
        payload["quick_source"] = "stored_report"
        payload["quick_note"] = (
            "Quick API runs return the stored frozen report; they do not re-seed profiles "
            "or perform live inference."
        )
        return payload
    return {
        "available": False,
        "quick": True,
        "quick_source": "none",
        "message": (
            "No stored benchmark report is available. Run scripts/run_benchmark.py to generate "
            "the frozen mock/replay report; quick mode does not re-seed the corpus."
        ),
        "label": "mock/replay",
        "provider_live": False,
        "live_status": "BLOCKED",
    }
