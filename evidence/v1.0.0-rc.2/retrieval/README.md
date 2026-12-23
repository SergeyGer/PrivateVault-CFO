# PV-1104 retrieval evaluation evidence

## Frozen configuration

* Corpus: `datasets/synthetic/corpus_v1` (manifest SHA-256
  `63126003873afd90d5ce74c53e4dce4b113ce669d97f08c000ca2c5d5e0d5646`), test
  profiles P09 and P10, 120 frozen retrieval questions per track.
* Collection: `pvcfo_chunks_bge_v1` (Cosine, 1024-d), 2361 indexed points.
* Embedding: local Ollama `bge-m3` (F16, 1024-d); `rag_embedding_batch_size=64`.
* Retrieval strategy: `hybrid_semantic_lexical_reranked`.
* Rerank: `rag_rerank_enabled=true`, `rag_rerank_candidates=40`,
  semantic weight 0.55, lexical weight 0.45; hard month/period, category,
  merchant, kind and workspace filters; document chunks deduplicated per
  document.
* `top_k=10`.
* Ollama CPU request options used for the frozen run: `num_thread=2`,
  `num_ctx=1024`, `num_batch=384`. The shared 12-thread runner was
  pathologically slow; the frozen run used a local pool of dedicated Ollama
  endpoints (`11443`, `11445`, `11446`, `11447`) and a resumable local
  embedding cache. The hashing collection `pvcfo_chunks_v1` (384-d) was not
  modified.

## P09/P10 data population

Transactions were seeded from the frozen ledger with `seed_profile_direct`
(P09 985 committed points, P10 955 including opening-balance postings; the
frozen corpus has 982 and 951 transactions respectively). Documents were
populated by `pvcfo.benchmark.corpus.seed_profile_documents`: each real corpus
file's SHA-256 was verified against `documents/documents.jsonl`, text was
extracted and masked through the local extraction/masking path, and chunks were
created from that text with deterministic document/chunk IDs. No expected hit
was synthesized.

The frozen bge run used `--skip-scanned --skip-receipts` (the OCR documents),
so it contains the text-bearing statements and CSV exports:

| Profile | Documents | Chunks | Kinds |
|---|---:|---:|---|
| P09 | 86 | 208 | 84 statements + 2 CSV |
| P10 | 98 | 213 | 96 statements + 2 CSV |

Scanned statements and receipt images were not seeded in this run; the
full benchmark's default seeding includes all document kinds. The skipped
documents lower document expected-set recall (P09 0.930556, P10 0.952778,
overall 0.941667) but not Recall@10 (any expected document in top 10), which is
1.0. This gap is documented, not fabricated.

## Measured results (`retrieval_eval_bge_m3.json`)

| Metric | P09 | P10 | Overall |
|---|---:|---:|---:|
| Transaction Recall@10 (any expected) | 1.00 | 1.00 | 1.0000 |
| Transaction expected-set recall@10 | 1.00 | 1.00 | 1.0000 |
| Transaction citation precision@10 | 1.00 | 1.00 | 1.0000 |
| Document Recall@10 (any expected) | 1.00 | 1.00 | 1.0000 |
| Document expected-set recall@10 | 0.9306 | 0.9528 | 0.9417 |
| Document citation precision@10 | 1.00 | 1.00 | 1.0000 |
| Failed queries (tx/doc) | 0 / 0 | 0 / 0 | 0 / 0 |
| Cross-profile violations | 0 | 0 | 0 |

The final frozen report was generated with a warm local embedding cache in
270.593 s; a cold local run is embedding-bound (the earlier pooled run recorded
1307.901 s before the cache was warm). The configuration, cache path and local
Ollama pool are recorded in the JSON. The retrieval targets of Recall@10 ≥
0.90 and citation precision ≥ 0.90 are met independently for transactions and
documents, with zero cross-profile violations.

For comparison, `retrieval_eval_hashing_baseline.json` (384-d hashing, same
questions, filters and reranker) also reached transaction 1.0/1.0 and document
1.0/1.0 (document expected-set recall 0.941667; cross-profile violations 0).

## Reproduce

```bash
# Run the retrieval-only evaluation. Use a separate collection; never write a
# 1024-d embedding space into pvcfo_chunks_v1.
PVC_FO_EMBEDDING_PROVIDER=ollama \
PVC_FO_EMBEDDING_MODEL=bge-m3 \
PVC_FO_EMBEDDING_DIM=1024 \
PVC_FO_QDRANT_COLLECTION=pvcfo_chunks_bge_v1 \
PVC_FO_LOCAL_LLM_BASE_URL=http://127.0.0.1:11434 \
.venv/bin/python scripts/run_retrieval_eval.py \
  --collection pvcfo_chunks_bge_v1 \
  --skip-scanned --skip-receipts \
  --embedding-batch-size 64 \
  --ollama-num-thread 2 --ollama-num-ctx 1024 --ollama-num-batch 384 \
  --output evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json
```

For local CPU speed, point `PVC_FO_LOCAL_LLM_BASE_URL` at a dedicated local
Ollama server (or use `--ollama-pool-urls` with local instances) and keep the
`num_thread`/`num_ctx`/`num_batch` options above. `--embedding-cache <sqlite>`
makes an interrupted run resumable. The hashing baseline can be reproduced the
same way with `PVC_FO_EMBEDDING_PROVIDER=hashing`,
`PVC_FO_EMBEDDING_DIM=384` and a separate collection.
