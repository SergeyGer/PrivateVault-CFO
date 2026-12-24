# MiniLM extended retrieval run

* Provider/model/dim: `fastembed` / `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` / 384
* Collection: `pvcfo_bench_rc3_minilm_v2`
* Query set: `retrieval_queries_v2` (manifest SHA-256 `81e224d4948975992df20fd8c8cb02bae905340de7eb2a30cc6b15c653fa3204`)
* Retrieval strategy: `hybrid_semantic_lexical_reranked`, top-k 10, rerank enabled, semantic weight 0.55 / lexical 0.45, 40 rerank candidates
* Embedding batch size: 16
* Ollama options: `{}`; cache: `None`
* Seeded: 203 documents / 448 chunks; OCR docs/pages: 11/11; OCR extraction seconds: 416.16
* Runtime: seed 456.40 s, index 319.92 s, evaluate 582.05 s, total 1372.65 s
* Answerable queries: 171 transaction / 171 document; failed: 0/0

| Track | Recall@10 | Expected-set Recall@10 | Citation precision |
|---|---:|---:|---:|
| Transaction | 0.9474 | 0.9136 | 0.8250 |
| Document | 0.9591 | 0.9474 | 0.8198 |

Unanswerable: 9 evaluated, 0 abstained, 9 false citations (abstention rate 0.0000, false-citation rate 1.0000).

Cross-profile violations: 0.

Document expected coverage by kind: receipt 17/18 (0.9444), scanned 19/19 (1.0000), text 151/157 (0.9618).

Misses:
* Transactions (9): q-P09-0063, q-P09-0065, q-P09-0070, q-P09-0072, q-P09-0078, q-P09-0079, q-P10-0095, q-P10-0102, q-P10-0105
* Documents (7): q-P09-0066, q-P09-0075, q-P09-0076, q-P09-0082, q-P10-0091, q-P10-0093, q-P10-0102

Raw evidence: `retrieval_eval_fastembed_minilm.json`; seed log: `seed_fastembed_minilm.json`.
