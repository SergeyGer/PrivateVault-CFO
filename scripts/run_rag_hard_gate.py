#!/usr/bin/env python3
"""Run or aggregate the frozen RAG-HARD-01 held-out gate evaluation.

Examples:
  # primary provider (local CPU BGE-M3 through Ollama; no cloud calls)
  .venv/bin/python scripts/run_rag_hard_gate.py --provider bge_m3 \
      --ollama-url http://127.0.0.1:11434 --query-batch-size 16

  # retained baselines
  .venv/bin/python scripts/run_rag_hard_gate.py --provider minilm
  .venv/bin/python scripts/run_rag_hard_gate.py --provider hashing

  # aggregate frozen run into metrics/rag_hard_gate.json
  .venv/bin/python scripts/run_rag_hard_gate.py --aggregate
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pvcfo.benchmark.corpus import load_corpus  # noqa: E402
from pvcfo.benchmark.rag_hard import (  # noqa: E402
    PRIMARY_PROVIDER,
    breakdowns,
    build_metrics_payload,
    evaluate_rows,
    financial_oracle_evaluation,
    load_frozen_dataset,
    old_unanswerable_regression,
    source_maps,
)
from pvcfo.config import get_settings  # noqa: E402
from pvcfo.rag.embeddings import FastEmbedEmbedder, HashingEmbedder, OllamaEmbedder  # noqa: E402
from pvcfo.rag.errors import RagUnavailableError  # noqa: E402
from pvcfo.rag.index import RagIndex  # noqa: E402

PROVIDER_CONFIG: dict[str, dict[str, Any]] = {
    "bge_m3": {
        "label": "bge-m3",
        "collection": "pvcfo_bench_rc3_bge_v2",
        "dim": 1024,
        "kind": "ollama",
        "model": "bge-m3",
    },
    "minilm": {
        "label": "fastembed-minilm",
        "collection": "pvcfo_bench_rc3_minilm_v2",
        "dim": 384,
        "kind": "fastembed",
        "model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    },
    "hashing": {
        "label": "hashing",
        "collection": "pvcfo_bench_rc3_hashing_v2",
        "dim": 384,
        "kind": "hashing",
        "model": "hashing-blake2b-384",
    },
}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _make_embedder(provider: str, args: argparse.Namespace) -> Any:
    config = PROVIDER_CONFIG[provider]
    if config["kind"] == "ollama":
        options = {
            "num_ctx": int(args.ollama_num_ctx),
            "num_batch": int(args.ollama_num_batch),
            "num_thread": int(args.ollama_num_thread),
        }
        return OllamaEmbedder(
            base_url=args.ollama_url,
            model=config["model"],
            dim=config["dim"],
            timeout=float(args.ollama_timeout),
            options=options,
        )
    if config["kind"] == "fastembed":
        return FastEmbedEmbedder(model_name=config["model"], dim=config["dim"])
    return HashingEmbedder(dim=config["dim"])


def _embed_texts(
    embedder: Any,
    texts: list[str],
    *,
    batch_size: int,
    retries: int = 3,
) -> dict[str, list[float]]:
    vectors: dict[str, list[float]] = {}
    unique = list(dict.fromkeys(texts))
    for start in range(0, len(unique), max(1, int(batch_size))):
        batch = unique[start : start + max(1, int(batch_size))]
        last_error: Exception | None = None
        for attempt in range(retries):
            try:
                rows = embedder.embed_batch(batch)
                if len(rows) != len(batch):
                    raise RuntimeError("embedding batch returned the wrong row count")
                for text, vector in zip(batch, rows, strict=True):
                    vectors[text] = np.asarray(vector, dtype=np.float32).reshape(-1).tolist()
                last_error = None
                break
            except RagUnavailableError as exc:
                last_error = exc
                if attempt + 1 < retries:
                    time.sleep(10.0 * (attempt + 1))
            except Exception as exc:  # noqa: BLE001 - local batch boundary
                last_error = exc
                if attempt + 1 < retries:
                    time.sleep(5.0 * (attempt + 1))
        if last_error is not None:
            raise last_error
        print(
            f"embedded {min(start + len(batch), len(unique))}/{len(unique)} unique queries",
            flush=True,
        )
    return vectors


def _provider_summary(provider: str, config: dict[str, Any], collection: str, args: argparse.Namespace, **extra: Any) -> dict[str, Any]:
    return {
        "provider": provider,
        "label": config["label"],
        "model": config["model"],
        "dim": config["dim"],
        "collection": collection,
        "generated_at": datetime.now(UTC).isoformat(),
        **extra,
    }


def run_provider(provider: str, args: argparse.Namespace) -> int:
    if provider not in PROVIDER_CONFIG:
        raise SystemExit(f"Unknown provider: {provider}")
    dataset = load_frozen_dataset(args.dataset_dir)
    base_settings = get_settings()
    corpus = load_corpus(base_settings)
    maps = source_maps(corpus)
    config = PROVIDER_CONFIG[provider]
    collection = args.collection or config["collection"]

    v2_path = ROOT / "datasets/synthetic/retrieval_queries_v2/questions.jsonl"
    v2_questions = _read_jsonl(v2_path)
    v2_unanswerable = [row for row in v2_questions if not row.get("answerable")]
    texts = [
        *[row["question"] for row in dataset["heldout"]],
        *[row["question"] for row in dataset["expanded_unanswerable"]],
        *[row["question"] for row in v2_unanswerable],
    ]
    started = time.perf_counter()
    embedder = _make_embedder(provider, args)
    print(f"provider={provider} collection={collection} unique_queries={len(set(texts))}", flush=True)
    vectors = _embed_texts(embedder, texts, batch_size=args.query_batch_size)
    embed_seconds = round(time.perf_counter() - started, 3)
    print(f"embedding finished in {embed_seconds}s", flush=True)

    index = RagIndex(settings=base_settings, collection=collection, embedder=embedder, timeout=float(args.qdrant_timeout))
    try:
        points = int(index.client.get_collection(collection).points_count or 0)
    except Exception as exc:  # noqa: BLE001
        index.close()
        raise SystemExit(f"Configured collection {collection!r} is unavailable: {type(exc).__name__}") from exc
    print(f"collection points={points}", flush=True)

    evaluate_started = time.perf_counter()
    heldout = evaluate_rows(
        dataset["heldout"],
        settings=base_settings,
        index=index,
        vectors=vectors,
        maps=maps,
        top_k=int(args.top_k),
        candidate_top_k=int(args.candidate_top_k),
    )
    expanded = evaluate_rows(
        dataset["expanded_unanswerable"],
        settings=base_settings,
        index=index,
        vectors=vectors,
        maps=maps,
        top_k=int(args.top_k),
        candidate_top_k=int(args.candidate_top_k),
    )
    regression_rows = evaluate_rows(
        v2_unanswerable,
        settings=base_settings,
        index=index,
        vectors=vectors,
        maps=maps,
        top_k=int(args.top_k),
        candidate_top_k=int(args.candidate_top_k),
    )
    regression = old_unanswerable_regression(regression_rows["rows"])
    evaluate_seconds = round(time.perf_counter() - evaluate_started, 3)
    index.close()

    raw_payload = {
        "provider": provider,
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset_manifest_path": str(dataset["manifest_path"]),
        "dataset_manifest_sha256": __import__("hashlib").sha256(
            Path(dataset["manifest_path"]).read_bytes()
        ).hexdigest(),
        "collection": collection,
        "points": points,
        "embedding": {
            "provider": getattr(embedder, "provider", None),
            "model": getattr(embedder, "model", config["model"]),
            "dim": getattr(embedder, "dim", config["dim"]),
            "query_batch_size": args.query_batch_size,
            "ollama_url": args.ollama_url if config["kind"] == "ollama" else None,
            "ollama_options": (
                {
                    "num_ctx": args.ollama_num_ctx,
                    "num_batch": args.ollama_num_batch,
                    "num_thread": args.ollama_num_thread,
                }
                if config["kind"] == "ollama"
                else None
            ),
        },
        "settings": {
            "top_k": args.top_k,
            "candidate_top_k": args.candidate_top_k,
            "rag_hybrid_semantic_weight": base_settings.rag_hybrid_semantic_weight,
            "rag_hybrid_lexical_weight": base_settings.rag_hybrid_lexical_weight,
            "rag_rerank_enabled": base_settings.rag_rerank_enabled,
            "rag_rerank_candidates": base_settings.rag_rerank_candidates,
            "strategy": "hybrid_semantic_lexical_reranked",
        },
        "timings": {
            "embed_seconds": embed_seconds,
            "evaluate_seconds": evaluate_seconds,
            "total_seconds": round(time.perf_counter() - started, 3),
        },
        "heldout": {
            "rows": heldout["rows"],
            "metrics": heldout["metrics"],
        },
        "expanded_unanswerable": {
            "rows": expanded["rows"],
            "metrics": expanded["metrics"],
        },
        "regression_9_questions": {
            "rows": regression_rows["rows"],
            "summary": regression,
        },
    }
    raw_name = f"raw_query_results_{provider}.json"
    raw_path = Path(args.evidence_dir) / raw_name
    _dump(raw_path, raw_payload)

    summary = _provider_summary(
        provider,
        config,
        collection,
        args,
        metrics=heldout["metrics"],
        breakdowns=breakdowns(heldout["rows"]),
        expanded_unanswerable={
            "metrics": expanded["metrics"],
            "breakdowns": breakdowns(expanded["rows"]),
        },
        regression_9_questions=regression,
        raw_results=raw_name,
        points=points,
        timings=raw_payload["timings"],
        embedding=raw_payload["embedding"],
        settings=raw_payload["settings"],
        evaluation_errors=heldout["metrics"].get("errors", 0),
    )
    provider_path = Path(args.evidence_dir) / f"provider_{provider}.json"
    _dump(provider_path, summary)
    print(json.dumps({"provider": provider, "metrics": heldout["metrics"], "expanded": expanded["metrics"], "regression_9": regression}, indent=2), flush=True)
    return 0


def _git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:  # noqa: BLE001
        return ""


def aggregate(args: argparse.Namespace) -> int:
    evidence_dir = Path(args.evidence_dir)
    dataset = load_frozen_dataset(args.dataset_dir)
    provider_results: dict[str, dict[str, Any]] = {}
    for provider in PROVIDER_CONFIG:
        path = evidence_dir / f"provider_{provider}.json"
        if path.is_file():
            provider_results[provider] = json.loads(path.read_text(encoding="utf-8"))
        else:
            provider_results[provider] = {
                "provider": provider,
                "status": "NOT_RUN",
                "metrics": {},
                "message": f"provider summary missing: {path}",
            }
    oracle_path = evidence_dir / "financial_oracle.json"
    if oracle_path.is_file():
        oracle = json.loads(oracle_path.read_text(encoding="utf-8"))
    else:
        oracle = financial_oracle_evaluation()
        _dump(oracle_path, oracle)
    commit = _git_commit()
    primary = provider_results.get(PRIMARY_PROVIDER) or {}
    regression_9 = primary.get("regression_9_questions") or {}
    payload = build_metrics_payload(
        provider_results=provider_results,
        primary_provider=PRIMARY_PROVIDER,
        dataset=dataset,
        oracle=oracle,
        commit=commit,
        regression_9=regression_9,
    )
    metrics_path = Path(args.metrics_output)
    _dump(metrics_path, payload)
    print(
        json.dumps(
            {
                "metrics_output": str(metrics_path),
                "gate_id": payload["gate_id"],
                "status": payload["status"],
                "checks": payload["checks"],
                "metrics": {
                    key: payload["metrics"].get(key)
                    for key in (
                        "transaction_recall_at_10",
                        "document_recall_at_10",
                        "transaction_citation_precision",
                        "document_citation_precision",
                        "unanswerable_detection_rate",
                        "false_abstention_rate",
                        "false_citations_unanswerable",
                        "cross_profile_violations",
                        "financial_oracle_agreement",
                        "errors",
                    )
                },
            },
            indent=2,
        ),
        flush=True,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", default="datasets/synthetic/rag_hard_v1")
    parser.add_argument("--evidence-dir", default="evidence/v1.0.0-rc.4/rag-hard")
    parser.add_argument("--metrics-output", default="evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json")
    parser.add_argument("--provider", choices=sorted(PROVIDER_CONFIG))
    parser.add_argument("--aggregate", action="store_true")
    parser.add_argument("--collection", default=None)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--ollama-num-ctx", type=int, default=128)
    parser.add_argument("--ollama-num-batch", type=int, default=64)
    parser.add_argument("--ollama-num-thread", type=int, default=4)
    parser.add_argument("--ollama-timeout", type=float, default=600.0)
    parser.add_argument("--query-batch-size", type=int, default=16)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--candidate-top-k", type=int, default=40)
    parser.add_argument("--qdrant-timeout", type=float, default=60.0)
    args = parser.parse_args(argv)
    if args.aggregate:
        return aggregate(args)
    if not args.provider:
        parser.error("either --provider or --aggregate is required")
    return run_provider(args.provider, args)


if __name__ == "__main__":
    raise SystemExit(main())
