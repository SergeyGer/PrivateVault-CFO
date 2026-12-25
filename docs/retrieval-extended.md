# Extended retrieval evaluation (PV-1205, rc.3)

This document records the completed retrieval-coverage extension for PV-1205.
It keeps the 120 frozen rc.2 questions and adds a frozen v2 query set, real OCR-seeded
scanned statements and receipts, and a three-provider comparison under the same
retriever/reranker configuration. Raw evidence is under
`evidence/v1.0.0-rc.3/retrieval/`; compact metrics are in
`evidence/v1.0.0-rc.3/metrics/retrieval_extended.json`. The rc.2 evidence and
numbers under `evidence/v1.0.0-rc.2/` are preserved.

> **rc.4 follow-up (PV-1303):** the retrieval-only abstention gap measured here
> is closed by the deterministic evidence gate `RAG-HARD-01`. See
> [rag-hard-gate.md](rag-hard-gate.md) for the frozen held-out evaluation,
> explicit `INSUFFICIENT_EVIDENCE` / `NOT_FOUND` / `REQUIRES_CLARIFICATION`
> statuses, and the BGE-M3 primary result. The rc.3 results and evidence in this
> document remain unchanged; the nine failed unanswerables are retained as a
> mandatory regression.

## Query set and independence

`datasets/synthetic/retrieval_queries_v2/questions.jsonl` is a self-contained
180-question P09/P10 test set. It contains the 120 unchanged rc.2 test questions
and 60 additions: 16 multilingual semantic, 16 paraphrases, 14 receipt, 5
scanned-statement and 9 unanswerable. Languages are en 136, de 25 and fr 19.
The manifest is `datasets/synthetic/retrieval_queries_v2/manifest.json`
(SHA-256 `81e224d4948975992df20fd8c8cb02bae905340de7eb2a30cc6b15c653fa3204`); the questions file SHA-256 is
`afe4b328f75709ac5c9db369c0a0d91cf3616ab61d1794ec26ae784426fccded`.

The additions were authored from the frozen corpus transaction/document labels
and OCR text read from the scanned statements and image receipts before any v2
retrieval run. No v2 result was used to choose wording, labels, thresholds or
retriever configuration. There is no separate v2 dev split: the additions were
authored for the P09/P10 test profiles, so this is an authoring-bias limitation
rather than a held-out tuning split. The 120 base questions are preserved
verbatim in the query file and their expected labels are unchanged.

## OCR seeding and metadata

The evaluation seeds every P09/P10 corpus document through the production
extraction, masking and chunking path. It does not synthesize text. There are
203 documents in the test profiles (180 statements, 4 CSV exports, 5 scanned
statements and 14 receipts) and 448 chunks. Eleven documents required OCR: all
5 scanned statements plus 6 image receipts (11 pages). The 180 text statements,
4 CSV files and 8 text-PDF receipts were text-extracted and were not re-OCRed.
The seed path refuses SHA-256 mismatches, records any skipped document with a
reason, and stores no raw text on the benchmark document (only masked text and
chunks). Document chunk points retain workspace/profile, document id, page,
chunk index and masked text; their date/currency come from the document's
`extraction_meta` period and currency. Page/chunk mapping is retained in
`DocumentChunk.page`/`chunk_index` and the Qdrant payload.

All three providers seeded the same 203 documents / 448 chunks and reported zero
skipped documents and zero extraction failures. OCR extraction runtime differed
by run because OCR was repeated under CPU contention; the exact values are in
the evidence JSON.

## Scoring definitions

* Transaction/document Recall@10 = any expected transaction/document retrieved
  in top 10. Expected-set recall = fraction of all expected items retrieved.
  Citation precision = expected retrieved / returned distinct items.
* Failed queries count as misses in recall.
* Unanswerable questions have no supporting evidence. They are excluded from
  recall/precision denominators. Abstention is defined as both enabled
  retrieval tracks returning zero citations; any citation is a false citation
  (false positive). The retrieval-only harness has no answer-generation
  abstention policy.
* Document coverage by kind uses grouped kinds `text` (statement/csv),
  `scanned` (scanned_statement) and `receipt`; a query counts as covered when at
  least one expected document of that kind is retrieved.
* No cross-profile mixing is allowed. Every returned transaction/document is
  checked against corpus profile maps.

## Results

| Provider | Tx Recall@10 | Tx expected R@10 | Tx precision | Doc Recall@10 | Doc expected R@10 | Doc precision | Unans abstention | Unans false citation | Cross-profile |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 | 0.9883 | 0.9766 | 0.8407 | 0.9942 | 0.9912 | 0.8417 | 0.0000 | 1.0000 | 0 |
| MiniLM | 0.9474 | 0.9136 | 0.8250 | 0.9591 | 0.9474 | 0.8198 | 0.0000 | 1.0000 | 0 |
| hashing | 0.8772 | 0.8623 | 0.7862 | 0.9708 | 0.9591 | 0.8287 | 0.0000 | 1.0000 | 0 |

Base 120 frozen questions now reach 1.0000 transaction/document Recall@10,
expected-set recall and citation precision for all three providers, because the
scanned statements and receipts are now indexed. The new 51 answerable additions
are reported separately in the evidence README and compact metrics.

### Per-language and per-type

See the tables in `evidence/v1.0.0-rc.3/retrieval/README.md` and the compact
per-language/per-question-type breakdowns in the metrics JSON. The main signal
is that bge-m3 retains high semantic recall on multilingual and paraphrase
queries, while hashing degrades sharply; MiniLM is between them. Citation
precision falls on the new semantic/paraphrase questions for all providers
because their top-10 fills with related but non-expected documents even when a
hit occurs. The base 120 remain perfect with the OCR documents now included.

### Unanswerable behavior

All three providers returned evidence for every unanswerable question: 0/9
abstained and 9/9 false citations (abstention rate 0.0000, false-citation rate
1.0000). This is expected from the current retrieval-only path, whose vector
fallback always returns nearest neighbors and has no abstention threshold.
The result is a measured gap, not a claim that the production product answers
unsupported questions; it shows that a retrieval-confidence/abstention gate is
still required.

### Failures

* bge-m3: 2 transaction misses
  (q-P09-0063, q-P09-0079), 1 document miss
  (q-P09-0082).
* MiniLM: 9 transaction misses,
  7 document misses.
* hashing: 21 transaction misses,
  5 document misses.
* No retrieval exceptions; all 171 answerable queries completed for each
  provider. Full miss IDs are in the compact metrics and per-provider JSON.

### Provider configuration and runtime

| Provider | Adapter | Model | Dim | Collection |
|---|---|---|---:|---|
| bge-m3 | ollama | bge-m3 | 1024 | pvcfo_bench_rc3_bge_v2 |
| MiniLM | fastembed | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 | 384 | pvcfo_bench_rc3_minilm_v2 |
| hashing | hashing | hashing-blake2b-384 | 384 | pvcfo_bench_rc3_hashing_v2 |

All runs use `hybrid_semantic_lexical_reranked`, top-k 10, semantic weight 0.55,
lexical weight 0.45, rerank enabled with 40 candidates, and the same frozen
query set. bge-m3 used a dedicated local Ollama instance with low-thread CPU
options `num_thread=2`, `num_ctx=1024`, `num_batch=384` and a separate resumable
embedding cache; MiniLM used fastembed; hashing used the deterministic
`hashing-blake2b-384` embedder. Collections were separate per provider and no
embedding space was mixed. Runtime is not a clean model comparison because OCR
was repeated per run under concurrent Arm E/OCR load, but measured values are
in the evidence JSON.

## Limitations

- The base 120 frozen rc.2 questions are copied unchanged; the 60 v2 additions were authored from corpus_v1 labels plus real OCR text before any v2 retrieval run. No v2 retrieval results were used to tune queries, labels, thresholds or retriever configuration.
- The v2 additions have no separate dev split because they were authored for the P09/P10 test profiles; this is an authoring-bias limitation, not a held-out tuning split.
- Scanned statements are duplicate OCR copies of text statements. Both are indexed and eligible, so document expected-set recall may require both while per-kind scanned coverage is reported separately; the fixed Qdrant payload has no doc_kind field.
- Unanswerable questions are scored structurally: abstention means both enabled retrieval tracks returned zero citations, and any returned citation is a false citation. The retrieval-only harness implements no answer-generation abstention policy.
- OCR uses local Tesseract through the production extraction path; OCR runtime includes extraction for scanned/image documents and is reported per run. Text PDFs/receipts are not OCRed.
- bge-m3 ran against a dedicated CPU-tuned local Ollama instance; MiniLM ran through fastembed and hashing is the deterministic offline baseline. Runtimes are not directly comparable.
- No provider run was fabricated or inferred; missing per-provider files would be reported as NOT_RUN by the evidence builder.

## Reproduce

Use a separate collection per provider and never point a non-hashing embedder at
`pvcfo_chunks_v1`.

```bash
# hashing baseline
PVC_FO_EMBEDDING_PROVIDER=hashing PVC_FO_EMBEDDING_DIM=384 \
PVC_FO_QDRANT_COLLECTION=pvcfo_bench_rc3_hashing_v2 \
.venv/bin/python scripts/run_retrieval_eval.py --query-set extended_v2 \
  --collection pvcfo_bench_rc3_hashing_v2 --embedding-batch-size 16 \
  --seed-log evidence/v1.0.0-rc.3/retrieval/seed_hashing.json \
  --output evidence/v1.0.0-rc.3/retrieval/retrieval_eval_hashing.json

# MiniLM via fastembed
PVC_FO_EMBEDDING_PROVIDER=fastembed \
PVC_FO_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 \
PVC_FO_EMBEDDING_DIM=384 \
PVC_FO_QDRANT_COLLECTION=pvcfo_bench_rc3_minilm_v2 \
.venv/bin/python scripts/run_retrieval_eval.py --query-set extended_v2 \
  --collection pvcfo_bench_rc3_minilm_v2 --embedding-batch-size 16 \
  --seed-log evidence/v1.0.0-rc.3/retrieval/seed_fastembed_minilm.json \
  --output evidence/v1.0.0-rc.3/retrieval/retrieval_eval_fastembed_minilm.json

# bge-m3 via a dedicated low-thread local Ollama server on 127.0.0.1:11450
PVC_FO_EMBEDDING_PROVIDER=ollama PVC_FO_EMBEDDING_MODEL=bge-m3 \
PVC_FO_EMBEDDING_DIM=1024 \
PVC_FO_QDRANT_COLLECTION=pvcfo_bench_rc3_bge_v2 \
PVC_FO_LOCAL_LLM_BASE_URL=http://127.0.0.1:11450 \
.venv/bin/python scripts/run_retrieval_eval.py --query-set extended_v2 \
  --collection pvcfo_bench_rc3_bge_v2 --embedding-batch-size 64 \
  --ollama-num-thread 2 --ollama-num-ctx 1024 --ollama-num-batch 384 \
  --embedding-cache /tmp/pv1205_bge_cache.sqlite \
  --seed-log evidence/v1.0.0-rc.3/retrieval/seed_bge_m3.json \
  --output evidence/v1.0.0-rc.3/retrieval/retrieval_eval_bge_m3.json
```
