# RAG-HARD-01 — Evidence Grounding and Abstention (rc.4)

Status: **PASS** for `v1.0.0-rc.4` on the frozen held-out set (primary provider
BGE-M3; local CPU Ollama, no cloud calls). Raw evidence and the detailed report
are in [`evidence/v1.0.0-rc.4/rag-hard/README.md`](../evidence/v1.0.0-rc.4/rag-hard/README.md)
and [`report.md`](../evidence/v1.0.0-rc.4/rag-hard/report.md); the
machine-readable gate record is
[`evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json`](../evidence/v1.0.0-rc.4/metrics/rag_hard_gate.json).

PV-1303 closes the rc.3 RAG quality gap with a deterministic evidence
acceptance gate. The gate validates relevance, metadata, source identifiers,
workspace/profile isolation, required entities and requested document kind. It
never uses LLM-generated confidence and never fabricates citations.

## 1. Runtime gate

The gate lives in `pvcfo/rag/gate.py`. It accepts retrieved candidates and
returns one of four explicit statuses:

| Status | Meaning |
|---|---|
| `SUPPORTED` | At least one citation passed every validation rule; only this status returns citations. |
| `INSUFFICIENT_EVIDENCE` | Candidates were retrieved, but none passed source/relevance/metadata validation. |
| `NOT_FOUND` | The request is understandable, but no supporting entity/period/document exists. |
| `REQUIRES_CLARIFICATION` | The request is ambiguous or internally conflicting (missing year, multiple merchants/categories/periods, merchant/category conflict, relative period without a reference date, etc.). |

Validation rules include:

* deterministic relevance score floor (`MIN_RELEVANCE_SCORE = 0.20`),
* workspace/profile equality, non-empty source identifiers and snippet,
* transaction counterparty/category/date and document period matching,
* required merchant, category, target term and document-kind matching,
* primary document-kind presence for receipt/scanned/CSV questions,
* deduplication and an independent top-10 cap for transaction and document
  citations.

The gate is shared by the held-out harness and runtime. `pvcfo/advisor/service.py`
sends evidence/lookup questions through it; non-evidence advisory questions keep
the ledger-derived numeric path so financial-oracle agreement is unchanged.
`POST /v1/rag/answer` exposes the same decision as an API response: either
citations with `SUPPORTED`, or an empty citation list with the explicit
abstention status and reason. The existing `/v1/rag/search` diagnostic route is
retained.

## 2. Frozen held-out data

`datasets/synthetic/rag_hard_v1/` is a new, self-contained held-out set frozen
before the final evaluation:

* `heldout_questions.jsonl`: 235 rows, 177 answerable + 58 unanswerable.
  Languages: en/de/fr. Profiles: P09/P10. Answerable categories include
  merchant, category, merchant_alias, multilingual_semantic, paraphrase,
  receipt, scanned_statement and csv_export. Expected labels cover text
  statements, CSV exports, scanned statements (OCR) and OCR/text receipts.
* `expanded_unanswerable_questions.jsonl`: separate 58-row unanswerable
  benchmark.
* `heldout_labels.json`, `expanded_unanswerable_labels.json`: explicit frozen
  labels.
* `manifest.json`: hashes, counts, provenance, frozen timestamps and frozen
  scoring rules/thresholds. Frozen at `2026-12-24T17:57:53.437618+00:00`;
  the final held-out executions started at `2026-12-24T17:58:06Z`.

Held-out question SHA-256:
`7f4b2a8397919f08b34f162190c5dd5ac15a616e31afb57c20e62bdbee94b117`.
The question wording/labels were authored from frozen corpus labels with fixed
templates; no held-out retrieval result was used to change questions, labels,
thresholds or gate rules. The v2 set (180 questions) and its nine failed
unanswerables remain unchanged and are used as development regression.

## 3. Mandatory thresholds and result

| Threshold | Requirement | BGE-M3 held-out value | Check |
|---|---:|---:|---|
| Transaction Recall@10 | ≥ 0.90 | 1.000000 | PASS |
| Document Recall@10 | ≥ 0.90 | 0.994350 | PASS |
| Transaction citation precision | ≥ 0.90 | 0.988701 | PASS |
| Document citation precision | ≥ 0.90 | 0.985876 | PASS |
| Unanswerable detection rate | ≥ 0.95 | 1.000000 | PASS |
| False abstention rate (answerable) | ≤ 0.05 | 0.000000 | PASS |
| False citations on unanswerable | = 0 | 0 | PASS |
| Cross-profile violations | = 0 | 0 | PASS |
| Financial oracle agreement | = 1.00 | 1.000000 | PASS |

All providers retained as baselines (`minilm`, `hashing`) produce the same
held-out decisions on this frozen set; their raw runs and metrics are in the
evidence directory. BGE-M3 is the approved primary and the declared PASS/FAIL
status is based on it.

Breakdowns (BGE-M3) are reported in full in the evidence report; key points:

* Text queries: 154, doc Recall@10 0.993506, doc precision 0.983766.
* Receipt: 14, scanned: 5, CSV: 4 — all metrics 1.000000, zero false
  abstentions.
* Languages: de 57, en 68, fr 52 answerable; all transaction Recall@10 1.0,
  document Recall@10 0.982456/1.0/1.0.
* Held-out unanswerables: 58/58 detected, 0 false citations; by category:
  absent merchant 12, unsupported category 10, out-of-history 8, ambiguous 8,
  conflicting 8, missing document 6, out-of-domain 6.
* Expanded unanswerables: 58/58 detected, 0 false citations.
* Old nine v2 unanswerables: 9/9 detected, 0 false citations (mandatory
  regression).
* Financial oracle: 120/120 frozen P09/P10 numeric tasks exact; routing
  120/120. The 120 figure is 60 tasks per profile, 20 per intent.

## 4. Evaluation and tests

Harness: `scripts/run_rag_hard_gate.py` (provider runs, aggregation) and
`pvcfo/benchmark/rag_hard.py` (metrics, breakdowns, oracle). Queries are
batch-embedded locally with the retained providers and evaluated against the
existing rc.3 Qdrant collections. No embedding spaces are mixed and no
cloud/paid endpoint is used.

```bash
# Final held-out provider runs (after the dataset is frozen)
.venv/bin/python scripts/run_rag_hard_gate.py --provider hashing --query-batch-size 64
.venv/bin/python scripts/run_rag_hard_gate.py --provider minilm --query-batch-size 64
.venv/bin/python scripts/run_rag_hard_gate.py --provider bge_m3 \
  --ollama-url http://127.0.0.1:11434 --query-batch-size 16 \
  --ollama-num-thread 4 --ollama-num-ctx 128 --ollama-num-batch 64
.venv/bin/python scripts/run_rag_hard_gate.py --aggregate

# Tests
.venv/bin/python -m pytest -q tests/unit/test_rag_gate.py \
  tests/unit/test_rag_hard_regression.py tests/unit/test_rag_retrieval.py \
  tests/unit/test_advisor_oracles.py
```

The regression test feeds the gate the full P09/P10 corpus candidate pool and
requires all nine old unanswerables to abstain with zero citations. Unit tests
cover relevance, metadata, source validation, required entities, doc-kind
presence, explicit statuses and multilingual query analysis. Tests do not assert
on held-out labels.

## 5. Known limitations

* Three held-out queries name the non-catalogue counterparty `FX Transfer`; the
  parser treats `transfer` as the transfer category and returns extra transfer
  citations (precision 0.333 on those queries). Overall precision remains above
  threshold. This is reported, not tuned away after the freeze.
* One German category-interest query returns its transaction but no validated
  document, causing the single document-recall miss (176/177).
* Held-out authoring-bias: templates were written after observing the v2
  development set; corpus facts can overlap v2 even though questions and labels
  are new.
* The gate is a citation-support gate, not a prose-answer generator. It
  intentionally returns an explicit abstention rather than an unsupported
  claim. Numeric answers remain exact through the separate deterministic
  ledger path.
