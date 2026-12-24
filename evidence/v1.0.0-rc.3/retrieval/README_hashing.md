# hashing extended retrieval run

* Provider/model/dim: `hashing` / `hashing-blake2b-384` / 384
* Collection: `pvcfo_bench_rc3_hashing_v2`
* Query set: `retrieval_queries_v2` (manifest SHA-256 `81e224d4948975992df20fd8c8cb02bae905340de7eb2a30cc6b15c653fa3204`)
* Retrieval strategy: `hybrid_semantic_lexical_reranked`, top-k 10, rerank enabled, semantic weight 0.55 / lexical 0.45, 40 rerank candidates
* Embedding batch size: 16
* Ollama options: `{}`; cache: `None`
* Seeded: 203 documents / 448 chunks; OCR docs/pages: 11/11; OCR extraction seconds: 163.53
* Runtime: seed 213.44 s, index 19.56 s, evaluate 525.65 s, total 758.67 s
* Answerable queries: 171 transaction / 171 document; failed: 0/0

| Track | Recall@10 | Expected-set Recall@10 | Citation precision |
|---|---:|---:|---:|
| Transaction | 0.8772 | 0.8623 | 0.7862 |
| Document | 0.9708 | 0.9591 | 0.8287 |

Unanswerable: 9 evaluated, 0 abstained, 9 false citations (abstention rate 0.0000, false-citation rate 1.0000).

Cross-profile violations: 0.

Document expected coverage by kind: receipt 17/18 (0.9444), scanned 19/19 (1.0000), text 153/157 (0.9745).

Misses:
* Transactions (21): q-P09-0061, q-P09-0062, q-P09-0064, q-P09-0065, q-P09-0067, q-P09-0070, q-P09-0071, q-P09-0072, q-P09-0073, q-P09-0075, q-P09-0076, q-P09-0078, q-P09-0079, q-P10-0092, q-P10-0093, q-P10-0095, q-P10-0099, q-P10-0100, q-P10-0101, q-P10-0103, q-P10-0105
* Documents (5): q-P09-0065, q-P09-0076, q-P09-0082, q-P10-0093, q-P10-0101

Raw evidence: `retrieval_eval_hashing.json`; seed log: `seed_hashing.json`.
