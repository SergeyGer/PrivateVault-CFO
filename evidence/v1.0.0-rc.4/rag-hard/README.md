# RAG-HARD-01 — Evidence Grounding and Abstention (v1.0.0-rc.4)

**Status: PASS** (primary provider BGE-M3, local evaluation, no cloud calls).

Generated: `2026-12-24T18:19:04Z` (aggregate). Frozen held-out manifest:
`2026-12-24T17:57:53.437618+00:00`. The frozen manifest was written before any
held-out retrieval run; see `frozen_split_manifest.json` and
`datasets/synthetic/rag_hard_v1/manifest.json`. Existing rc.3 evidence,
the 180-question v2 set and its nine failed unanswerables were not modified.

## What was added

* Deterministic runtime gate in `pvcfo/rag/gate.py` with explicit statuses
  `SUPPORTED`, `INSUFFICIENT_EVIDENCE`, `NOT_FOUND` and
  `REQUIRES_CLARIFICATION`. Validation covers relevance score, metadata,
  source identifiers, workspace/profile isolation, requested document kind
  and required merchant/category/period/target entities. No LLM confidence is
  used.
* Gate integration in the advisor evidence path (`pvcfo/advisor/service.py`)
  and the new explicit `/v1/rag/answer` route. Evidence-gate questions return
  citations or an explicit abstention; deterministic local numeric answers are
  unchanged.
* New frozen held-out set `datasets/synthetic/rag_hard_v1/`:
  * `heldout_questions.jsonl`: 235 rows (177 answerable, 58 unanswerable),
    en/de/fr, P09/P10, text statements plus CSV, scanned statements and OCR
    receipts, multilingual/paraphrase/merchant-alias categories.
  * `expanded_unanswerable_questions.jsonl`: separate 58-question unanswerable
    benchmark.
  * `heldout_labels.json`, `expanded_unanswerable_labels.json`, and
    `manifest.json` (freeze hashes, thresholds, scoring rules, timestamp).
* Held-out harness `scripts/run_rag_hard_gate.py` and reusable evaluation code
  `pvcfo/benchmark/rag_hard.py`.
* Unit/regression tests in `tests/unit/test_rag_gate.py` and
  `tests/unit/test_rag_hard_regression.py`; the old nine unanswerables are
  retained verbatim as a mandatory regression.
* Gate documentation: `docs/rag-hard-gate.md`.

## Frozen dataset hashes

| File | SHA-256 |
|---|---|
| `heldout_questions.jsonl` | `7f4b2a8397919f08b34f162190c5dd5ac15a616e31afb57c20e62bdbee94b117` |
| `heldout_labels.json` | `5931b1d1d2a393904cd7c74ba56b2978b5885b66208d8baa1593986865c8a540` |
| `expanded_unanswerable_questions.jsonl` | `15c7d53682b3efb5a4936c0a990eba97839d543e8565687bd6c25f7fd328a070` |
| `expanded_unanswerable_labels.json` | `545a9c10da62139221796930c7ef34f9112ee63e93bccc08f229bb50cf31d46c` |

Held-out manifest SHA-256 recorded by the aggregate:
`dd108f9cd8dcceda117e998b066e66cb2a087387cfc05e950119e08b2045f513`.

## Primary held-out results (BGE-M3, 177 answerable / 58 unanswerable)

| Metric | Value | Threshold | Check |
|---|---:|---:|---|
| Transaction Recall@10 | 1.000000 | ≥ 0.90 | PASS |
| Document Recall@10 | 0.994350 | ≥ 0.90 | PASS |
| Transaction citation precision | 0.988701 | ≥ 0.90 | PASS |
| Document citation precision | 0.985876 | ≥ 0.90 | PASS |
| Unanswerable detection rate | 1.000000 | ≥ 0.95 | PASS |
| False abstention rate (answerable) | 0.000000 | ≤ 0.05 | PASS |
| False citations on unanswerable questions | 0 | = 0 | PASS |
| Cross-profile retrieval violations | 0 | = 0 | PASS |
| Financial oracle agreement (120 tasks) | 1.000000 | ≥ 1.00 | PASS |
| Evaluation errors | 0 | — | — |

**Overall gate status: PASS.** Exact checks, per-provider rows, breakdowns and
raw query results are in `provider_*.json`, `raw_query_results_*.json`,
`report.md` and `../metrics/rag_hard_gate.json`.

### Baselines retained

| Provider | Tx Recall@10 | Doc Recall@10 | Tx precision | Doc precision | Unans detection | False citations | Cross-profile |
|---|---:|---:|---:|---:|---:|---:|---:|
| bge_m3 (primary) | 1.000000 | 0.994350 | 0.988701 | 0.985876 | 1.000000 | 0 | 0 |
| minilm | 1.000000 | 0.994350 | 0.988701 | 0.985876 | 1.000000 | 0 | 0 |
| hashing | 1.000000 | 0.994350 | 0.988701 | 0.985876 | 1.000000 | 0 | 0 |

All providers return zero false abstentions, zero false citations and zero
cross-profile violations. The identical decisions reflect the gate's
deterministic metadata/entity constraints on this held-out set; BGE-M3 was the
approved primary and its raw run, collection and timings are retained.

## Regression and expanded benchmarks

* Old nine v2 unanswerables: **9/9 detected, 0 false citations**; all rows are
  in `raw_query_results_*.json` under `regression_9_questions`.
* Expanded unanswerable benchmark (58 rows, separate from held-out):
  **58/58 detected, 0 false citations** for all three providers.
* By held-out unanswerable category (all 1.0 detection): absent merchant 12/12,
  ambiguous 8/8, conflicting 8/8, missing document 6/6, out-of-domain 6/6,
  out-of-history 8/8, unsupported category 10/10.
* By held-out document target: text 154, receipt 14, scanned 5, CSV 4; all
  answerable queries are supported with zero false abstentions.

## Reproduce

```bash
.venv/bin/python scripts/build_rag_hard_dataset.py \
  --output datasets/synthetic/rag_hard_v1 --freeze

.venv/bin/python scripts/run_rag_hard_gate.py --provider hashing --query-batch-size 64
.venv/bin/python scripts/run_rag_hard_gate.py --provider minilm --query-batch-size 64
.venv/bin/python scripts/run_rag_hard_gate.py --provider bge_m3 \
  --ollama-url http://127.0.0.1:11434 --query-batch-size 16 \
  --ollama-num-thread 4 --ollama-num-ctx 128 --ollama-num-batch 64
.venv/bin/python scripts/run_rag_hard_gate.py --aggregate
```

The reproduction runs use the already seeded rc.3 P09/P10 Qdrant collections:
`pvcfo_bench_rc3_bge_v2`, `pvcfo_bench_rc3_minilm_v2` and
`pvcfo_bench_rc3_hashing_v2`. No cloud/paid calls are made. Query vectors are
embedded locally (Ollama BGE-M3, fastembed MiniLM, or deterministic hashing);
the gate harness passes those vectors into the same deterministic retriever and
gate used at runtime.

## Files in this directory

* `frozen_split_manifest.json` — copy of the pre-run freeze manifest.
* `provider_{bge_m3,minilm,hashing}.json` — per-provider metrics,
  breakdowns, expanded-unanswerable summary and nine-question regression.
* `raw_query_results_{bge_m3,minilm,hashing}.json` — per-query raw gate
  decisions, citations, expected/returned counts and diagnostics.
* `financial_oracle.json` — 120-task frozen numeric oracle result.
* `report.md` — detailed threshold/breakdown report.
* `run.log` — command-run log and printed summaries.
* `checksums.sha256` — checksums for these files.

## Known limitations

* The held-out set was authored from frozen corpus labels/templates after the
  v2 development set; queries and labels are new, but corpus facts can overlap
  with v2. This is an authoring-bias limitation, not tuning on held-out results.
* The primary status uses BGE-M3; identical baseline decisions are reported
  rather than hidden.
* Three held-out `FX Transfer` queries (a non-catalogue counterparty whose
  name contains the transfer category word) return extra transfer citations,
  lowering per-query precision to 0.333; overall precision remains above the
  mandatory threshold. One category-interest query (`rh-P09-0027`) returns the
  transaction but no validated document, causing the single document-recall
  miss (176/177). These are recorded as gate limitations, not silently tuned
  after the freeze.
* The gate measures deterministic citation support, not the usefulness of a
  prose answer. Numeric answer exactness is measured separately by the 120-task
  frozen financial oracle (120/120).
