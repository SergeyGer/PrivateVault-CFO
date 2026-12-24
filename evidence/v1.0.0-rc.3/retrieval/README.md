# PV-1205 extended retrieval coverage evidence (v1.0.0-rc.3)

Generated: `2026-12-24T13:16:59.823579+00:00`; baseline commit: `86a74f7e24218f10043d794e78651232190a018e` (uncommitted rc.3 working tree). Corpus manifest SHA-256: `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`. All three provider runs completed and are measured below. The rc.2 evidence and numbers were left untouched.

## Frozen query set

`datasets/synthetic/retrieval_queries_v2/` (self-contained, 180 questions):

| Question type | Count |
|---|---:|
| category | 48 |
| merchant | 48 |
| merchant_alias | 24 |
| multilingual_semantic | 16 |
| paraphrase | 16 |
| receipt | 14 |
| scanned_statement | 5 |
| unanswerable | 9 |
| **Total** | **180** |

Languages: en 136 (includes all 120 unchanged base questions), de 25, fr 19. Answerable 171, unanswerable 9. Expected document kinds: text 152, receipt 14, scanned 5, none 9. The query manifest SHA-256 is `81e224d4948975992df20fd8c8cb02bae905340de7eb2a30cc6b15c653fa3204`; the questions file SHA-256 is `afe4b328f75709ac5c9db369c0a0d91cf3616ab61d1794ec26ae784426fccded`.

The 120 base questions are copied unchanged from `corpus_v1/retrieval_questions.jsonl` (14 of them already label a scanned statement and 4 label a receipt). The 60 additions were authored from frozen corpus labels and real OCR text before any v2 retrieval run. No query wording, label, threshold or retriever setting was tuned on v2 results. There is no separate v2 dev split; this is an authoring-bias limitation, not held-out tuning.

## OCR and seeding

All P09/P10 documents were seeded through the production extraction, masking and chunking path: 203 documents (180 statements, 4 CSV exports, 5 scanned statements, 14 receipts), 448 chunks. Eleven documents required OCR (5 scanned statements + 6 image receipts); 11 pages were OCRed. The 180 text statements, 4 CSV files and 8 text-PDF receipts were text-extracted, not re-OCRed. Zero documents were skipped and there were zero extraction failures. Each provider run re-extracted the corpus; OCR extraction runtime and seed/index/evaluate split are reported below.

| Provider | Docs | Chunks | OCR docs/pages | OCR s | Seed s | Index s | Eval s | Total s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 | 203 | 448 | 11/11 | 154.48 | 192.02 | 87.52 | 366.67 | 646.25 |
| MiniLM | 203 | 448 | 11/11 | 416.16 | 456.40 | 319.92 | 582.05 | 1372.65 |
| hashing | 203 | 448 | 11/11 | 163.53 | 213.44 | 19.56 | 525.65 | 758.67 |

Qdrant document chunk points carry workspace, document id, page, chunk index, masked text, and document period-end date/currency from `extraction_meta`; `DocumentChunk.page` and `chunk_index` are retained. No raw text is stored on the benchmark `Document` rows (`extracted_text=None`).

## Results (171 answerable + 9 unanswerable)

Ratios rounded to 4 decimals; full 6-decimal values and per-provider rows are in `evidence/v1.0.0-rc.3/metrics/retrieval_extended.json` and the provider JSONs. Failed queries count as misses.

| Provider | Tx Recall@10 | Tx expected R@10 | Tx precision | Doc Recall@10 | Doc expected R@10 | Doc precision | Unans abstention | Unans false citation | Cross-profile |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 | 0.9883 | 0.9766 | 0.8407 | 0.9942 | 0.9912 | 0.8417 | 0.0000 | 1.0000 | 0 |
| MiniLM | 0.9474 | 0.9136 | 0.8250 | 0.9591 | 0.9474 | 0.8198 | 0.0000 | 1.0000 | 0 |
| hashing | 0.8772 | 0.8623 | 0.7862 | 0.9708 | 0.9591 | 0.8287 | 0.0000 | 1.0000 | 0 |

### Base 120 frozen questions (rc.2 query set, extended index)

| Provider | Tx queries | Tx Recall@10 | Tx expected R@10 | Tx precision | Doc queries | Doc Recall@10 | Doc expected R@10 | Doc precision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 | 120 | 1.0000 | 1.0000 | 1.0000 | 120 | 1.0000 | 1.0000 | 1.0000 |
| MiniLM | 120 | 1.0000 | 1.0000 | 1.0000 | 120 | 1.0000 | 1.0000 | 1.0000 |
| hashing | 120 | 1.0000 | 1.0000 | 1.0000 | 120 | 1.0000 | 1.0000 | 1.0000 |

### New 60 v2 additions (51 answerable)

| Provider | Tx queries | Tx Recall@10 | Tx expected R@10 | Tx precision | Doc queries | Doc Recall@10 | Doc expected R@10 | Doc precision |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 | 51 | 0.9608 | 0.9216 | 0.4659 | 51 | 0.9804 | 0.9706 | 0.4693 |
| MiniLM | 51 | 0.8235 | 0.7105 | 0.4134 | 51 | 0.8627 | 0.8235 | 0.3958 |
| hashing | 51 | 0.5882 | 0.5382 | 0.2832 | 51 | 0.9020 | 0.8627 | 0.4255 |

Seeding the OCR documents closes the rc.2 gap: all three providers now get Recall@10 1.0 and expected-set recall 1.0 on the unchanged base 120. The new semantic/paraphrase queries expose lower citation precision (top-10 contains more non-expected documents) even where recall is high.

### Per-language (answerable)

| Provider | Lang | n | Tx Recall@10 | Tx precision | Doc Recall@10 | Doc precision | Unans false-citation rate |
|---|---|---:|---:|---:|---:|---:|---:|
| bge-m3 | de | 22 | 0.9545 | 0.4673 | 1.0000 | 0.4712 | 1.0000 |
| bge-m3 | en | 133 | 1.0000 | 0.9620 | 1.0000 | 0.9624 | 1.0000 |
| bge-m3 | fr | 16 | 0.9375 | 0.3458 | 0.9375 | 0.3479 | 1.0000 |
| MiniLM | de | 22 | 0.7273 | 0.3682 | 0.9545 | 0.3992 | 1.0000 |
| MiniLM | en | 133 | 0.9850 | 0.9583 | 0.9850 | 0.9499 | 1.0000 |
| MiniLM | fr | 16 | 0.9375 | 0.3458 | 0.7500 | 0.3167 | 1.0000 |
| hashing | de | 22 | 0.4091 | 0.1300 | 0.9091 | 0.4182 | 1.0000 |
| hashing | en | 133 | 0.9699 | 0.9530 | 1.0000 | 0.9561 | 1.0000 |
| hashing | fr | 16 | 0.7500 | 0.3021 | 0.8125 | 0.3333 | 1.0000 |

### Per-question-type (answerable)

| Provider | Type | n | Tx Recall@10 | Tx expected R@10 | Tx precision | Doc Recall@10 | Doc expected R@10 | Doc precision |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 | category | 48 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| bge-m3 | merchant | 48 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| bge-m3 | merchant_alias | 24 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| bge-m3 | multilingual_semantic | 16 | 0.9375 | 0.8906 | 0.4796 | 1.0000 | 1.0000 | 0.4740 |
| bge-m3 | paraphrase | 16 | 1.0000 | 0.9219 | 0.4540 | 1.0000 | 0.9688 | 0.5042 |
| bge-m3 | receipt | 14 | 1.0000 | 1.0000 | 0.4101 | 0.9286 | 0.9286 | 0.3417 |
| bge-m3 | scanned_statement | 5 | 0.8000 | 0.8000 | 0.6167 | 1.0000 | 1.0000 | 0.7000 |
| MiniLM | category | 48 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| MiniLM | merchant | 48 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| MiniLM | merchant_alias | 24 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| MiniLM | multilingual_semantic | 16 | 0.8125 | 0.6719 | 0.4052 | 0.8125 | 0.7500 | 0.3865 |
| MiniLM | paraphrase | 16 | 0.7500 | 0.5302 | 0.3792 | 0.8125 | 0.7500 | 0.3573 |
| MiniLM | receipt | 14 | 1.0000 | 1.0000 | 0.4131 | 0.9286 | 0.9286 | 0.3417 |
| MiniLM | scanned_statement | 5 | 0.6000 | 0.6000 | 0.5500 | 1.0000 | 1.0000 | 0.7000 |
| hashing | category | 48 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| hashing | merchant | 48 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| hashing | merchant_alias | 24 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| hashing | multilingual_semantic | 16 | 0.5000 | 0.3406 | 0.2333 | 0.8750 | 0.7812 | 0.4198 |
| hashing | paraphrase | 16 | 0.3125 | 0.3125 | 0.1406 | 0.8750 | 0.8438 | 0.4188 |
| hashing | receipt | 14 | 1.0000 | 1.0000 | 0.4078 | 0.9286 | 0.9286 | 0.3417 |
| hashing | scanned_statement | 5 | 0.6000 | 0.6000 | 0.5500 | 1.0000 | 1.0000 | 0.7000 |

### Coverage by document kind

Coverage means at least one expected document of that kind was retrieved; denominator is the number of answerable queries whose expected set contains that kind. Base questions account for 14 scanned and 4 receipt expectations, and all are covered; the single receipt miss is q-P09-0082 (multi-lingual receipt query).

| Provider | Receipt | Scanned | Text |
|---|---:|---:|---:|
| bge-m3 | 17/18 (0.9444) | 19/19 (1.0000) | 157/157 (1.0000) |
| MiniLM | 17/18 (0.9444) | 19/19 (1.0000) | 151/157 (0.9618) |
| hashing | 17/18 (0.9444) | 19/19 (1.0000) | 153/157 (0.9745) |

### Unanswerable queries

Definition: no supporting evidence exists in the corpus. They are excluded from recall/precision denominators. Abstention = both enabled retrieval tracks return zero citations; a false citation = either track returns at least one. The retrieval-only harness has no answer-generation abstention policy. All providers return top-k evidence for every unanswerable query because the vector fallback always retrieves candidates.

| Provider | Evaluated | Abstained | False citations | Abstention rate | False-citation rate |
|---|---:|---:|---:|---:|---:|
| bge-m3 | 9 | 0 | 9 | 0.0000 | 1.0000 |
| MiniLM | 9 | 0 | 9 | 0.0000 | 1.0000 |
| hashing | 9 | 0 | 9 | 0.0000 | 1.0000 |

### Failures and misses

No provider run had retrieval exceptions (`failures=[]`), and every attempted query completed. Retrieval misses (no expected evidence in top 10):

* **bge-m3** — transaction misses (2): q-P09-0063, q-P09-0079; document misses (1): q-P09-0082.
* **MiniLM** — transaction misses (9): q-P09-0063, q-P09-0065, q-P09-0070, q-P09-0072, q-P09-0078, q-P09-0079, q-P10-0095, q-P10-0102, q-P10-0105; document misses (7): q-P09-0066, q-P09-0075, q-P09-0076, q-P09-0082, q-P10-0091, q-P10-0093, q-P10-0102.
* **hashing** — transaction misses (21): q-P09-0061, q-P09-0062, q-P09-0064, q-P09-0065, q-P09-0067, q-P09-0070, q-P09-0071, q-P09-0072, q-P09-0073, q-P09-0075, q-P09-0076, q-P09-0078, q-P09-0079, q-P10-0092, q-P10-0093, q-P10-0095, q-P10-0099, q-P10-0100, q-P10-0101, q-P10-0103, q-P10-0105; document misses (5): q-P09-0065, q-P09-0076, q-P09-0082, q-P10-0093, q-P10-0101.

## Runtime and provider settings

| Provider | Adapter | Model | Dim | Collection |
|---|---|---|---:|---|
| bge-m3 | ollama | bge-m3 | 1024 | pvcfo_bench_rc3_bge_v2 |
| MiniLM | fastembed | sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 | 384 | pvcfo_bench_rc3_minilm_v2 |
| hashing | hashing | hashing-blake2b-384 | 384 | pvcfo_bench_rc3_hashing_v2 |

bge-m3 used a dedicated local Ollama server with the frozen low-thread options (`num_thread=2`, `num_ctx=1024`, `num_batch=384`) and a resumable local vector cache copied from the rc.2 cache. MiniLM used fastembed; hashing is the deterministic offline baseline. Runtimes are not comparable because OCR was repeated per run under varying CPU contention.

## Limitations

- The base 120 frozen rc.2 questions are copied unchanged; the 60 v2 additions were authored from corpus_v1 labels plus real OCR text before any v2 retrieval run. No v2 retrieval results were used to tune queries, labels, thresholds or retriever configuration.
- The v2 additions have no separate dev split because they were authored for the P09/P10 test profiles; this is an authoring-bias limitation, not a held-out tuning split.
- Scanned statements are duplicate OCR copies of text statements. Both are indexed and eligible, so document expected-set recall may require both while per-kind scanned coverage is reported separately; the fixed Qdrant payload has no doc_kind field.
- Unanswerable questions are scored structurally: abstention means both enabled retrieval tracks returned zero citations, and any returned citation is a false citation. The retrieval-only harness implements no answer-generation abstention policy.
- OCR uses local Tesseract through the production extraction path; OCR runtime includes extraction for scanned/image documents and is reported per run. Text PDFs/receipts are not OCRed.
- bge-m3 ran against a dedicated CPU-tuned local Ollama instance; MiniLM ran through fastembed and hashing is the deterministic offline baseline. Runtimes are not directly comparable.
- No provider run was fabricated or inferred; missing per-provider files would be reported as NOT_RUN by the evidence builder.

## Reproduce

The exact rc.3 commands are in `docs/retrieval-extended.md`. Never write a non-hashing embedding space into `pvcfo_chunks_v1`; each provider here used a separate collection. The rc.2 evidence under `evidence/v1.0.0-rc.2/` was not modified.

