#!/usr/bin/env python3
"""Run the PV-1104/PV-1205 retrieval-only evaluation for P09/P10.

This seeds both benchmark profiles (transactions plus faithful Document /
DocumentChunk rows derived from the frozen corpus files, including OCR
scanned statements and receipts), rebuilds one Qdrant collection with the
configured local embedding provider, and runs either the 120 frozen rc.2 test
questions (``--query-set frozen_v1``) or the 180-question extended v2 set
(``--query-set extended_v2``). Transaction and document retrieval run
independently; v2 unanswerable questions are scored for abstention and false
citations. It does not run the full A-F benchmark.

Example (local bge-m3, no cloud):
  PVC_FO_EMBEDDING_PROVIDER=ollama PVC_FO_EMBEDDING_MODEL=bge-m3 \
  PVC_FO_EMBEDDING_DIM=1024 PVC_FO_QDRANT_COLLECTION=pvcfo_chunks_bge_v1 \
  .venv/bin/python scripts/run_retrieval_eval.py \
      --output evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json

Extended rc.3 example (all document kinds, v2 queries, dedicated Ollama):
  PVC_FO_EMBEDDING_PROVIDER=ollama PVC_FO_EMBEDDING_MODEL=bge-m3 \
  PVC_FO_EMBEDDING_DIM=1024 PVC_FO_QDRANT_COLLECTION=pvcfo_bench_rc3_bge_v2 \
  .venv/bin/python scripts/run_retrieval_eval.py \
      --query-set extended_v2 --collection pvcfo_bench_rc3_bge_v2 \
      --seed-log evidence/v1.0.0-rc.4/retrieval/seed_bge_m3.json \
      --output evidence/v1.0.0-rc.4/retrieval/retrieval_eval_bge_m3.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import update  # noqa: E402

from pvcfo.benchmark.corpus import (  # noqa: E402
    file_sha256,
    load_corpus,
    load_retrieval_query_set,
    query_counts,
)
from pvcfo.benchmark.harness import _seed_profile  # noqa: E402
from pvcfo.benchmark.retrieval import (  # noqa: E402
    evaluate_retrieval,
    rebuild_index_for_workspace,
)
from pvcfo.config import reload_settings  # noqa: E402
from pvcfo.db.models import Document  # noqa: E402
from pvcfo.rag.embeddings import OllamaEmbedder  # noqa: E402
from pvcfo.rag.index import RagIndex  # noqa: E402
from pvcfo.rag.retrieval import HYBRID_RERANK_STRATEGY  # noqa: E402


class CachingOllamaEmbedder(OllamaEmbedder):
    """Ollama embedder with an optional persistent SQLite embedding cache.

    The cache stores only a SHA-256 key and the 1024-d float32 vector; no text
    is persisted.  It makes a long CPU-only evaluation resumable after an
    interruption.  With ``--embedding-cache`` passed, a rerun skips vectors
    already computed for the same model/dimension/text.
    """

    def __init__(self, *args, cache_path: str | Path, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        path = Path(cache_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._cache_path = path
        self._cache = sqlite3.connect(str(path))
        self._cache.execute("PRAGMA journal_mode=WAL")
        self._cache.execute("PRAGMA synchronous=NORMAL")
        self._cache.execute(
            "CREATE TABLE IF NOT EXISTS embeddings ("
            "cache_key TEXT PRIMARY KEY, vector BLOB NOT NULL)"
        )
        self._cache.commit()

    def _key(self, text: str) -> str:
        material = f"{self.model}|{self.dim}|{text}".encode()
        return hashlib.sha256(material).hexdigest()

    def _lookup(self, keys: list[str]) -> dict[str, np.ndarray]:
        found: dict[str, np.ndarray] = {}
        # SQLite's parameter limit is high but keep the query small.
        for start in range(0, len(keys), 500):
            chunk = keys[start : start + 500]
            placeholders = ",".join("?" for _ in chunk)
            rows = self._cache.execute(
                f"SELECT cache_key, vector FROM embeddings WHERE cache_key IN ({placeholders})",
                chunk,
            ).fetchall()
            for key, blob in rows:
                vector = np.frombuffer(blob, dtype=np.float32).copy()
                if vector.shape == (self.dim,):
                    found[key] = vector
        return found

    def _store(self, rows: list[tuple[str, np.ndarray]]) -> None:
        if not rows:
            return
        self._cache.executemany(
            "INSERT OR REPLACE INTO embeddings (cache_key, vector) VALUES (?, ?)",
            [
                (key, np.asarray(vector, dtype=np.float32).tobytes())
                for key, vector in rows
            ],
        )
        self._cache.commit()

    def embed(self, text: str) -> np.ndarray:
        key = self._key(text)
        found = self._lookup([key])
        if key in found:
            return found[key]
        vector = super().embed(text)
        self._store([(key, vector)])
        return vector

    def embed_batch(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        keys = [self._key(text) for text in texts]
        found = self._lookup(keys)
        missing_indices = [index for index, key in enumerate(keys) if key not in found]
        if missing_indices:
            missing_texts = [texts[index] for index in missing_indices]
            vectors = super().embed_batch(missing_texts)
            for index, vector in zip(missing_indices, vectors, strict=False):
                key = keys[index]
                found[key] = np.asarray(vector, dtype=np.float32)
            self._store([(keys[index], found[keys[index]]) for index in missing_indices])
        return np.vstack([found[key] for key in keys]).astype(np.float32, copy=False)


class PooledCachingOllamaEmbedder(CachingOllamaEmbedder):
    """Caching embedder that spreads missing texts across local Ollama servers.

    Each worker is a plain local ``OllamaEmbedder``; the SQLite cache is owned
    by the main thread only.  This is an evaluation aid for CPU-only hosts,
    where a single Ollama runner can only use a few threads efficiently.
    """

    def __init__(self, *, base_urls: list[str], cache_path: str | Path, **kwargs) -> None:
        if not base_urls:
            raise ValueError("At least one Ollama base URL is required")
        super().__init__(base_url=base_urls[0], cache_path=cache_path, **kwargs)
        self.base_urls = [url.rstrip("/") for url in base_urls]
        self._workers = [
            OllamaEmbedder(
                base_url=url,
                model=self.model,
                dim=self.dim,
                timeout=self.timeout,
                options=self.options,
            )
            for url in self.base_urls
        ]

    def embed_batch(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        keys = [self._key(text) for text in texts]
        found = self._lookup(keys)
        missing_indices = [index for index, key in enumerate(keys) if key not in found]
        if missing_indices:
            groups: list[list[int]] = [[] for _ in self._workers]
            for position, index in enumerate(missing_indices):
                groups[position % len(self._workers)].append(index)

            def run_worker(worker: OllamaEmbedder, indices: list[int]):
                if not indices:
                    return indices, np.zeros((0, self.dim), dtype=np.float32)
                return indices, worker.embed_batch([texts[i] for i in indices])

            with ThreadPoolExecutor(max_workers=len(self._workers)) as executor:
                futures = [
                    executor.submit(run_worker, worker, indices)
                    for worker, indices in zip(self._workers, groups, strict=False)
                    if indices
                ]
                for future in futures:
                    indices, vectors = future.result()
                    for index, vector in zip(indices, vectors, strict=False):
                        found[keys[index]] = np.asarray(vector, dtype=np.float32)
            self._store([(keys[index], found[keys[index]]) for index in missing_indices])
        return np.vstack([found[key] for key in keys]).astype(np.float32, copy=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        default="evidence/v1.0.0-rc.2/retrieval/retrieval_eval.json",
        help="JSON output path",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="Qdrant collection override (default: settings.qdrant_collection)",
    )
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument(
        "--strategy",
        default=HYBRID_RERANK_STRATEGY,
        help="retrieval strategy name (default: hybrid_semantic_lexical_reranked)",
    )
    parser.add_argument(
        "--query-set",
        choices=("frozen_v1", "extended_v2"),
        default="frozen_v1",
        help=(
            "frozen_v1 keeps the 120 rc.2 test questions; extended_v2 loads the "
            "self-contained 180-question P09/P10 set under datasets/synthetic/retrieval_queries_v2"
        ),
    )
    parser.add_argument(
        "--no-documents",
        action="store_true",
        help="skip faithful Document/DocumentChunk seeding (transactions only)",
    )
    parser.add_argument(
        "--skip-scanned",
        action="store_true",
        help="skip scanned (OCR-only) statement PDFs when seeding documents",
    )
    parser.add_argument(
        "--skip-receipts",
        action="store_true",
        help="skip receipt images/PDFs (OCR) when seeding documents",
    )
    parser.add_argument(
        "--embedding-batch-size",
        type=int,
        default=None,
        help="override rag_embedding_batch_size for this evaluation",
    )
    parser.add_argument(
        "--ollama-num-thread",
        type=int,
        default=None,
        help="pass Ollama option num_thread (useful for CPU-only hosts)",
    )
    parser.add_argument(
        "--ollama-num-ctx",
        type=int,
        default=None,
        help="pass Ollama option num_ctx for embedding requests",
    )
    parser.add_argument(
        "--ollama-num-batch",
        type=int,
        default=None,
        help="pass Ollama option num_batch for embedding requests",
    )
    parser.add_argument(
        "--embedding-cache",
        default=None,
        help="optional SQLite file used to cache/reuse bge vectors across reruns",
    )
    parser.add_argument(
        "--ollama-pool-urls",
        default=None,
        help="optional comma-separated local Ollama base URLs used in parallel",
    )
    parser.add_argument(
        "--seed-log",
        default=None,
        help="optional JSON path for the per-document OCR/seed log",
    )
    args = parser.parse_args(argv)

    settings = reload_settings()
    if args.embedding_batch_size:
        settings = settings.model_copy(
            update={"rag_embedding_batch_size": int(args.embedding_batch_size)}
        )
    collection = args.collection or settings.qdrant_collection
    if collection == "pvcfo_chunks_v1" and settings.embedding_provider != "hashing":
        print(
            "Refusing to write a non-hashing embedding space into pvcfo_chunks_v1; "
            "choose a separate collection such as pvcfo_chunks_bge_v1.",
            file=sys.stderr,
        )
        return 2

    ollama_options: dict[str, int] = {}
    for option, value in (
        ("num_thread", args.ollama_num_thread),
        ("num_ctx", args.ollama_num_ctx),
        ("num_batch", args.ollama_num_batch),
    ):
        if value is not None:
            ollama_options[option] = int(value)
    embedder_override = None
    pool_urls = [
        item.strip()
        for item in (args.ollama_pool_urls or "").split(",")
        if item.strip()
    ]
    if (settings.embedding_provider or "").strip().lower() == "ollama" and (
        ollama_options or args.embedding_cache or pool_urls
    ):
        embedder_kwargs = {
            "model": settings.embedding_model,
            "dim": settings.embedding_dim,
            "timeout": settings.local_llm_timeout_seconds,
            "options": ollama_options,
        }
        if pool_urls:
            if not args.embedding_cache:
                print(
                    "--ollama-pool-urls requires --embedding-cache",
                    file=sys.stderr,
                )
                return 2
            embedder_override = PooledCachingOllamaEmbedder(
                base_urls=pool_urls,
                cache_path=args.embedding_cache,
                **embedder_kwargs,
            )
        elif args.embedding_cache:
            embedder_override = CachingOllamaEmbedder(
                base_url=settings.local_llm_base_url,
                cache_path=args.embedding_cache,
                **embedder_kwargs,
            )
        else:
            embedder_override = OllamaEmbedder(
                base_url=settings.local_llm_base_url,
                **embedder_kwargs,
            )

    corpus = load_corpus(settings)
    if args.query_set == "extended_v2":
        query_set = load_retrieval_query_set(settings)
        questions = query_set["queries"]
        query_set_payload = {
            "query_set_version": query_set["query_set_version"],
            "query_manifest_sha256": query_set["manifest_sha256"],
            "query_questions_sha256": query_set["questions_sha256"],
            "query_manifest_path": str(query_set["manifest_path"]),
            "query_questions_path": str(query_set["questions_path"]),
            "query_counts": query_set["counts"],
        }
    else:
        questions = corpus.questions(split="test")
        query_set_payload = {
            "query_set_version": "frozen_v1",
            "query_manifest_sha256": None,
            "query_questions_sha256": file_sha256(
                corpus.root / "retrieval_questions.jsonl"
            ),
            "query_manifest_path": None,
            "query_questions_path": str(corpus.root / "retrieval_questions.jsonl"),
            "query_counts": query_counts(questions),
        }
    temp_root = Path(tempfile.mkdtemp(prefix="pvcfo-retrieval-eval-"))
    started = time.perf_counter()
    profiles: dict[str, dict] = {}
    index: RagIndex | None = None
    try:
        seed_started = time.perf_counter()
        for profile_id in ("P09", "P10"):
            info = _seed_profile(
                corpus,
                settings,
                temp_root,
                profile_id,
                collection,
                seed_documents=not args.no_documents,
                include_scanned=not args.skip_scanned,
                include_receipts=not args.skip_receipts,
            )
            profiles[profile_id] = info
        seed_seconds = round(time.perf_counter() - seed_started, 3)
        for info in profiles.values():
            info["session"] = info["factory"]()
        first = profiles["P09"]
        index = RagIndex(
            settings=first["settings"],
            collection=collection,
            timeout=30.0,
            embedder=embedder_override,
        )
        index_started = time.perf_counter()
        for position, (profile_id, info) in enumerate(profiles.items()):
            rebuild_index_for_workspace(
                info["session"],
                info["settings"],
                profile_id,
                index,
                recreate_collection=position == 0,
            )
            info["session"].execute(
                update(Document)
                .where(Document.workspace_id == profile_id)
                .values(status="INDEXED")
            )
            info["session"].commit()
        index_seconds = round(time.perf_counter() - index_started, 3)
        evaluate_started = time.perf_counter()
        result = evaluate_retrieval(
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
            top_k=args.top_k,
            strategy=args.strategy,
        )
        evaluate_seconds = round(time.perf_counter() - evaluate_started, 3)
        result["status"] = "RAN"
        result["seeded_documents"] = {
            profile_id: {
                key: value
                for key, value in (info.get("documents") or {}).items()
                if key not in {"extraction_failures", "document_log", "documents_skipped_details"}
            }
            for profile_id, info in profiles.items()
        }
        result["seed_extraction_failures"] = {
            profile_id: (info.get("documents") or {}).get("extraction_failures", [])
            for profile_id, info in profiles.items()
        }
        seed_log = {
            "generated_at": datetime.now(UTC).isoformat(),
            "profiles": {
                profile_id: {
                    "seed_seconds": info.get("seed_seconds"),
                    "transactions": info.get("seeded"),
                    "documents": info.get("documents"),
                }
                for profile_id, info in profiles.items()
            },
        }
        if args.seed_log:
            seed_log_path = Path(args.seed_log)
            seed_log_path.parent.mkdir(parents=True, exist_ok=True)
            seed_log_path.write_text(
                json.dumps(seed_log, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        result["seed"] = seed_log
        payload = {
            "generated_at": datetime.now(UTC).isoformat(),
            "corpus_manifest_sha256": corpus.manifest_file_sha256,
            "collection": collection,
            "embedding": {
                "provider": getattr(index.embedder, "provider", None),
                "model": getattr(index.embedder, "model", None),
                "dim": getattr(index.embedder, "dim", None),
            },
            "query_set": query_set_payload,
            "timings": {
                "seed_seconds": seed_seconds,
                "index_seconds": index_seconds,
                "evaluate_seconds": evaluate_seconds,
            },
            "settings": {
                "embedding_provider": settings.embedding_provider,
                "embedding_model": settings.embedding_model,
                "embedding_dim": settings.embedding_dim,
                "embedding_batch_size": settings.rag_embedding_batch_size,
                "qdrant_collection": collection,
                "ollama_embedding_options": ollama_options,
                "embedding_cache": args.embedding_cache,
                "ollama_pool_urls": pool_urls,
                "rag_hybrid_semantic_weight": settings.rag_hybrid_semantic_weight,
                "rag_hybrid_lexical_weight": settings.rag_hybrid_lexical_weight,
                "rag_rerank_enabled": settings.rag_rerank_enabled,
                "rag_rerank_candidates": settings.rag_rerank_candidates,
                "top_k": args.top_k,
                "strategy": args.strategy,
            },
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "result": result,
        }
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        summary = {
            "output": str(output),
            "collection": collection,
            "embedding": payload["embedding"],
            "query_set_version": query_set_payload["query_set_version"],
            "transaction_recall_at_10": result.get("transaction_recall_at_10"),
            "transaction_citation_precision": result.get("transaction_citation_precision"),
            "document_status": result.get("document_status"),
            "document_recall_at_10": result.get("document_recall_at_10"),
            "document_expected_recall_at_10": result.get("document_expected_recall_at_10"),
            "document_citation_precision": result.get("document_citation_precision"),
            "unanswerable_abstention_rate": (result.get("unanswerable") or {}).get(
                "abstention_rate"
            ),
            "unanswerable_false_citation_rate": (result.get("unanswerable") or {}).get(
                "false_citation_rate"
            ),
            "cross_profile_violations": result.get("cross_profile_violations"),
            "elapsed_seconds": payload["elapsed_seconds"],
        }
        print(json.dumps(summary, indent=2))
        return 0
    finally:
        for info in profiles.values():
            try:
                if info.get("session") is not None:
                    info["session"].close()
            except Exception:  # noqa: BLE001
                pass
            try:
                info["engine"].dispose()
            except Exception:  # noqa: BLE001
                pass
        if index is not None:
            index.close()
        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
