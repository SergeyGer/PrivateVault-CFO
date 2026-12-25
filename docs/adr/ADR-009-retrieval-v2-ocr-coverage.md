# ADR-009: Extended retrieval query set v2 and OCR-seeded document coverage

- **Status:** Accepted for `v1.0.0-rc.3` (date 2026-12-24); rc.4 retains the v2
  evidence as history. RAG-HARD-01 (ADR-010) is the rc.4 retrieval release gate
  and passes on a new frozen held-out set.
- **Decision owner:** Project maintainer
- **Related requirements:** `FR-08`, `SEC-03`, `AC-09`, `NFR-03`

## Context

The rc.2 retrieval evaluation seeded only text statements and CSV exports and
used 120 transaction and 120 document questions. It reached Recall@10 1.0 and
citation precision 1.0 for fastembed MiniLM, hashing and a CPU-tuned local
bge-m3 run, but the 5 scanned statements and 14 receipts in P09/P10 were skipped
and multilingual/paraphrase/hard queries and unanswerable questions were not
covered. The retrieval target therefore looked better than the true document
coverage. rc.3 needed a harder, OCR-aware evaluation without tuning on its own
results or fabricating a quality claim.

## Decision

1. **Freeze a self-contained 180-question v2 set.** Keep all 120 rc.2 questions
   unchanged and add 60 authored before any v2 run: 16 multilingual, 16
   paraphrase, 14 receipt, 5 scanned-statement and 9 unanswerable. The set is
   stored under `datasets/synthetic/retrieval_queries_v2/` with a manifest and
   question hash; languages are en 136, de 25, fr 19.
2. **Seed the full P09/P10 document set through production paths.** Use the
   production extraction/masking/chunking path for 203 documents (180 statements,
   4 CSV exports, 5 scans, 14 receipts), 448 chunks, including 11 OCR documents
   and 11 OCR pages; 0 documents skipped and 0 extraction failures.
3. **Evaluate all three providers under the same retriever configuration.**
   `bge-m3` (local Ollama), fastembed MiniLM and hashing were run; cross-profile
   violations were checked on every returned row. The v2 set has no separate dev
   split; this is recorded as an authoring-bias limitation.
4. **Report precision and unanswerable behaviour honestly.** Report transaction
   and document Recall@10, expected-set recall and citation precision, plus
   unanswerable abstention/false citations. Failed queries count as misses. Do
   not present the rc.2 1.0/1.0 text-only result as full-corpus quality.
5. **Keep the evaluation separate from the frozen mock/replay benchmark.**
   Retrieval v2 does not change `benchmarks/results/latest.json`, AC-09 or the
   release gate; it is separate labelled evidence.

## Consequences

Positive:

* Scanned statements and receipts are now included in document retrieval, and the
  base 120-question set remains directly comparable to rc.2.
* Hard-query precision and the unanswerable weakness are visible instead of
  being hidden by the easy text-only set.

Negative / accepted:

* The best provider's citation precision is **0.8407/0.8417** on transactions/
  documents, below 0.90, and all providers abstained on **0/9** unanswerable
  questions while falsely citing **9/9**. The harness has no answer-generation
  abstention policy.
* Scanned statements are duplicate OCR copies of text statements; both are
  indexed and eligible, so document expected-set recall may require both.
* The v2 additions have no separate dev split, and OCR runtime is not directly
  comparable across providers (Tesseract vs fastembed vs dedicated Ollama).
* No production user data is used; the benchmark is synthetic-only.

## Alternatives considered

* Extend only the text-only set: rejected; it would leave the documented
  scan/receipt coverage gap.
* Tune retrieval or query wording after seeing v2 results: rejected, because the
  frozen query set is meant to measure honest coverage.
* Claim high precision from the base 120 questions only: rejected; the extended
  results and unanswerable weakness must be reported together.

## Implementation and verification

* Query set: `datasets/synthetic/retrieval_queries_v2/` (manifest and question
  hashes in `evidence/v1.0.0-rc.3/retrieval/`).
* Evidence: `evidence/v1.0.0-rc.3/retrieval/`,
  `evidence/v1.0.0-rc.3/metrics/retrieval_extended.json`,
  [docs/retrieval-extended.md](../retrieval-extended.md).
* Result: bge-m3 transaction/document Recall@10 0.9883/0.9942, expected recall
  0.9766/0.9912, citation precision 0.8407/0.8417; MiniLM 0.9474/0.9591;
  hashing 0.8772/0.9708; 0 cross-profile violations; 0/9 unanswerable
  abstention and 9/9 false citations for every provider. Base 120 questions
  remain 1.0/1.0/1.0.
