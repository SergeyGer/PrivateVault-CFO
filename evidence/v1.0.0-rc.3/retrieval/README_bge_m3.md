# bge-m3 extended retrieval run

* Provider/model/dim: `ollama` / `bge-m3` / 1024
* Collection: `pvcfo_bench_rc3_bge_v2`
* Query set: `retrieval_queries_v2` (manifest SHA-256 `81e224d4948975992df20fd8c8cb02bae905340de7eb2a30cc6b15c653fa3204`)
* Retrieval strategy: `hybrid_semantic_lexical_reranked`, top-k 10, rerank enabled, semantic weight 0.55 / lexical 0.45, 40 rerank candidates
* Embedding batch size: 64
* Ollama options: `{"num_batch": 384, "num_ctx": 1024, "num_thread": 2}`; cache: `/tmp/pv1205_bge_cache.sqlite`
* Seeded: 203 documents / 448 chunks; OCR docs/pages: 11/11; OCR extraction seconds: 154.48
* Runtime: seed 192.02 s, index 87.52 s, evaluate 366.67 s, total 646.25 s
* Answerable queries: 171 transaction / 171 document; failed: 0/0

| Track | Recall@10 | Expected-set Recall@10 | Citation precision |
|---|---:|---:|---:|
| Transaction | 0.9883 | 0.9766 | 0.8407 |
| Document | 0.9942 | 0.9912 | 0.8417 |

Unanswerable: 9 evaluated, 0 abstained, 9 false citations (abstention rate 0.0000, false-citation rate 1.0000).

Cross-profile violations: 0.

Document expected coverage by kind: receipt 17/18 (0.9444), scanned 19/19 (1.0000), text 157/157 (1.0000).

Misses:
* Transactions (2): q-P09-0063, q-P09-0079
* Documents (1): q-P09-0082

Raw evidence: `retrieval_eval_bge_m3.json`; seed log: `seed_bge_m3.json`.
