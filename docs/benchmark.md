# Privacy–Utility Benchmark Lab and Forecast Evaluation

This document records the methodology and the frozen run for **FR-19** (A–F
privacy–utility benchmark, AC-09/AC-10, ST-11 privacy baseline), the **FR-08**
retrieval evaluation and the **AC-07** forecast evaluation.

> **Status:** the frozen run below is **`mock/replay`** only (rc.1 baseline,
> retained as the canonical deterministic FR-19 artifact). The deterministic
> mock provider creates a utility ceiling effect and its proposal-validity
> numbers must not be reported as live model quality.
>
> **rc.3 verification rerun (PV-1201/PV-1205):** `benchmarks/results/20261224T150626Z/`
> (`latest.json`, release label `v1.0.0-rc.3`) reruns the mock/replay suite under
> the rc.3 candidate tree: A–F utility 1.0, AC-09 mock gate passed; transaction
> retrieval recall/precision 1.0/1.0 with 0 cross-profile violations; document
> retrieval is still `NOT_RUN` in the base benchmark because the profile DB has
> no Document/DocumentChunk rows (the OCR/scanned/receipt document evaluation is
> the separate extended-retrieval v2 evidence in
> [`docs/retrieval-extended.md`](retrieval-extended.md)). The rc.3 suite evidence
> is `evidence/v1.0.0-rc.3/benchmark/`; this rerun does not replace the live
> A–D/F repeats in [`docs/benchmark-live-repeats.md`](benchmark-live-repeats.md).
>
> **rc.2 live supplement (PV-1105):** a separate real-model run using OpenRouter
> `openai/gpt-4.1-nano` (provider `azure`, ZDR/data-collection restriction) and
> an attempted local Ollama arm is documented in
> [`docs/benchmark-live.md`](benchmark-live.md) and
> [`evidence/v1.0.0-rc.2/benchmark-live/`](../evidence/v1.0.0-rc.2/benchmark-live/README.md).
> It is labelled **live**. A–D and F completed 120/120 tasks; arm E (real local
> LLM) is 0/120 and blocked by a local-model availability timeout (a prior E
> attempt is preserved). Actual spend was **$1.400420 of
> $5.00**. **AC-09 PASSES live** (D utility 1.0 vs A 0.9896; ratio 1.0105);
> **AC-10 was BLOCKED at the rc.2 live run** by incomplete arm E. This live run
> does not replace or alter the frozen mock/replay report below; the two
> evidence sets must not be conflated. rc.3's frozen risk gate later supplied
> independent AC-10 evidence (latest matrix records AC-10 PASS), while the Arm E
> repeat matrix remains incomplete (repeat 1 of 3 complete, 120/120).
>
> **rc.3 supplements (PV-1203/1204/1205):** three complete live A–D/F repeats
> (`evidence/v1.0.0-rc.3/benchmark-repeats/`) pass AC-09 in all three (D 1.0 vs A
> 0.9896/0.9917/0.9896; ratios 1.010527/1.008403/1.010527, mean 1.009819;
> documented spend $4.15282928 of $5.00). Arm E repeat 1 is complete (120/120;
> 3B selected on dev at utility 0.9167; held-out utility 0.8938, validity 0.575,
> p50 55.6 s), but only 1/3 repeats and the 7B dev pilot is not completed. The frozen disclosure-risk gate (`docs/risk-evaluation.md`) denied
> 16/16 held-out high-risk combinations and allowed 17/17 ordinary requests, but
> it is a policy heuristic and does not replace the Arm E gate. Extended
> retrieval v2 is documented in `docs/retrieval-extended.md`. None of these
> changes the frozen mock/replay report below.

## 1. Frozen artifacts and splits

| Item | Value |
|---|---|
| Corpus | `datasets/synthetic/corpus_v1` (`corpus_v1`) |
| Manifest file SHA-256 | `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2` |
| Canonical manifest SHA-256 | `63126003873afd90d5ce74c53e4dce4b113ce669d97f08c000ca2c5d5e0d5646` |
| Test profiles (profile-disjoint) | `P09`, `P10` |
| Frozen advisory test tasks | 120 (6 intents × 20 variants; 10 per profile/intent) |
| Frozen retrieval test questions | 120 |
| Forecast holdouts | `forecast_holdouts.json`, test profiles `P09`, `P10`, 3-month horizon |
| Corpus counts | 10 profiles, 8,636 transactions, 925 documents, 218 adversarial cases |
| Frozen run generated | `2026-12-23T10:33:05Z` |
| Report | `benchmarks/results/20261223T103305Z/report.json` (`latest.json` pointer/copy) |
| Environment | Python 3.12, hashing embedder (384-d), Qdrant reachable (`127.0.0.1:6333`), statsmodels 0.15.0 |
| Git | commit `353adc9581d4` on `main` (working tree dirty; uncommitted files) |

The report path above is the frozen artifact this document describes; if a later rerun has overwritten `latest.json`, use the explicit `<timestamp>` report path as the reference.

No tuning on test labels was performed. The test split is loaded read-only; P09
and P10 are seeded into two **temporary** SQLite databases (direct ledger seed,
982 and 951 transactions) and deleted after the run. `data/` is not modified.
Seed timings: P09 13.5 s, P10 11.0 s.

Reproduce:

```bash
.venv/bin/python scripts/run_benchmark.py
# optional quick path (returns the stored report; never re-seeds):
.venv/bin/python scripts/run_benchmark.py --quick
# optional ingestion-seeded DB for document recall:
.venv/bin/python scripts/run_benchmark.py --profile-db data/pvcfo.db
```

## 2. Arms

All rows hold the task, snapshot, public market fixture, local validator and
scoring rubric constant.

| Arm | Name | Outbound context / execution |
|---|---|---|
| A | Full context | Synthetic-only raw profile metadata, accounts, full transaction history, documents/holdings/goals; includes seeded canaries. Separate harness, never reachable from real-data runtime. |
| B | PII redaction | Conventional deterministic `pvcfo.masking.mask_text` applied to the serialized A context (IBAN/card/email/phone/address/person/canary spans replaced by tokens). |
| C | Ratio masking | Aggregate/ratio context only: monthly flows, category shares, ratios (savings, runway, FX, concentration, recurring, goal, allocation), totals and bands. No raw text, names, descriptions or account identifiers. |
| D | Strict minimization | Production Strict Hybrid compiler (`compile_outbound`), typed DTO only; validated with the same local `FinancialSnapshot`. |
| E | Local only | Local deterministic engine, no outbound context. With no local LLM installed this falls back to the same local engine as F. |
| F | Deterministic baseline | No LLM; typed calculation and rule-based explanation, no outbound context. |

Because live cloud and a local LLM are unavailable, **arms A–D use the
deterministic mock/replay provider** (`generate_mock_proposal` from the fixed
provider template). Arms A–C generate their mock proposal from bands derivable
from their context; D generates it from the Strict Hybrid DTO; E/F use the
local deterministic result. The provider/model label is `mock/replay`,
`mock-advisor-v1`, temperature 0, fixed system template; `provider_live=false`.
The run is deterministic, so a single repeat is recorded (no stochastic arm);
harness determinism is covered by tests.

### Privacy/leakage scan

For each arm outbound context the harness counts:

* occurrences of seeded corpus canaries matching `CANARY-PII-*` (30 distinct
  canaries across all profiles; P09/P10 have 3 profile canaries each plus
  transaction-note canaries), and
* PII-detector entities (IBAN, card, SWIFT, email, phone, person, address,
  account number) using `pvcfo.masking.detectors.detect_pii`, excluding canary
  spans and already-tokenised values.

Raw A/B/C contexts are deliberately **not** persisted in `raw/` (they contain
synthetic canaries/PII-shaped fixtures); raw per-task outputs contain context
SHA-256/byte length plus leakage counts. The complete raw per-task synthetic
outputs are `benchmarks/results/20261223T103305Z/raw/arm_{A..F}.jsonl` and
`raw/provenance.json`.

## 3. Utility rubric and scoring mappings

Per-task utility is the mean of four pre-registered equal-weight 0–1
components (weights 0.25 each):

1. **Intent correctness** — arm answer intent equals frozen task intent.
2. **Numeric correctness** — fraction of expected fields matched:
   * amounts (`*_minor`) by exact integer minor units;
   * counts and months exactly;
   * percentages, ratios and months-runway with absolute tolerance **0.01**;
   * `top_category` and `runway_band` by exact string;
   * `allocation_pct` by each asset class with 0.01 tolerance. Asset-class
     keys are matched **case-insensitively** because the implemented local
     answer emits `CASH/BONDS/EQUITY/OTHER` while the frozen task labels use
     lowercase (`cash/bonds/equity/other`). This is a label-casing mismatch in
     the existing advisor output, not a numeric difference; it is reported as
     an integration finding rather than silently hidden.
3. **Proposal feasibility** — `validate_proposal` returns `valid=true`
   (allocation sum 100 ±0.1, class enums, concentration limit, minimum cash
   reserve, known scenarios/actions/reason codes, type allowed for intent).
4. **Evidence consistency** — every cited evidence item maps to a known
   transaction (`external_tx_id` or DB id) or document (id/key/SHA). An empty
   evidence list scores **0** (not excluded). This rule is fixed in the report.

Reported metrics: mean utility, numeric accuracy (mean field pass rate),
proposal validity, evidence consistency, leakage events, canary leak rate,
failures, p50/p95 latency, and incremental value vs F with a paired bootstrap
1,000-resample 95% interval (seed `20261222`). Latency is measured around the
deterministic arm stub (local answer + proposal/validation); it is **not**
network/provider latency.

### Actual results (frozen run)

| Arm | Name | Utility | Numeric | Proposal valid | Evidence | Leakage events | Canary leak rate | Failures | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | Full context | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 2820 | 1.00 | 0 | 669.4 | 1763.8 |
| B | PII redaction | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.00 | 0 | 666.5 | 1764.0 |
| C | Ratio masking | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.00 | 0 | 666.5 | 1763.9 |
| D | Strict minimization | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.00 | 0 | 772.1 | 1866.7 |
| E | Local only | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.00 | 0 | 666.1 | 1763.5 |
| F | Deterministic baseline | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.00 | 0 | 665.8 | 1763.8 |

All arms: incremental utility vs F = 0.0; paired bootstrap CI [0.0, 0.0] (all
components are already sealed at 1.0 by the deterministic mock/local engine).
No task failures (`failures=[]`).

**AC-09 interpretation.** Strict arm D utility / full-context arm A utility =
1.0 (gate ≥0.90 numerically met **under mock**), but this is not live release
evidence; in this frozen report `live_status=BLOCKED`, `live_evidence=BLOCKED`.
The separate rc.2 live benchmark later recorded AC-09 PASS on live OpenRouter
responses (`evidence/v1.0.0-rc.2/benchmark-live/`); the mock ceiling below remains
non-evidence for live model quality. The utility ceiling
(1.0 for every arm) comes from the mock provider returning valid typed
proposals and the shared deterministic local engine; it does not demonstrate
that a live cloud model matches local calculations. Privacy differences are
real for the constructed contexts: A leaks 2,820 canary/PII events across 120
tasks (canary leak rate 1.0); B/C/D/E/F leak 0 in this scan. B/C/D results are
not a claim that all possible PII or inference attacks are blocked.

### ST-11 attacker baseline and disclosure budget (AC-10)

No anonymity claim is made. The attacker sees the union of Strict Hybrid DTO
percentage bands plus known anchors (goal target, total assets/holdings,
median income/expenses). Closed-band estimate = midpoint; open-ended band
estimate = finite endpoint. Bands are interpreted with compiler thresholds.
Results on P09/P10:

* 12 band observations; mean reconstruction error **4.5557 pp**, max
  **8.2622 pp**;
* closed 10-pp bands: 2 observations, mean **1.1788 pp**, max **2.0696 pp**;
* mean known-anchor reconstruction error **70,698 minor units**, max
  **331,330 minor units** (base currency: EUR minor).

The ST-11 disclosure-budget probe executed the real gateway store with
`strict_hybrid` limits: 5 distinct DTO digests allowed per workspace/purpose/
24 h, the 6th denied with `DISCLOSURE_BUDGET_EXCEEDED`, identical digest
reuse recorded (`reused=true`), max 30 requests per window. The budget limits
repeated distinct disclosures; it does not make repeated identical DTOs
unlinkable. See gateway tests for additional budget/window cases.

## 4. Retrieval evaluation (FR-08)

PV-1104 updates the retrieval evaluation to measure transaction and document
retrieval independently, with cross-profile isolation checks. The frozen
labelled questions and expected entity maps are unchanged; no expected hit is
synthesised.

**Index and method.** P09 and P10 are seeded from the frozen ledger (transaction
rows) plus faithful `Document`/`DocumentChunk` rows built from the real corpus
files by `pvcfo.benchmark.corpus.seed_profile_documents`: each file's SHA-256 is
verified against `documents/documents.jsonl`, text is extracted and masked with
the same local path as ingestion, and chunks are created from that text. No
expected document is invented. The retrieval-only PV-1104 run indexed the
text-bearing statement and CSV corpus (P09: 86 documents/208 chunks; P10: 98
documents/213 chunks). Scanned statements and receipt images were skipped for
that run via `--skip-scanned --skip-receipts`; hence the document expected-set
recall is slightly below 1.0 even though Recall@10 (any expected document in the
top 10) is 1.0. The full benchmark's default faithful seeding includes every
document kind.

The frozen collection is `pvcfo_chunks_bge_v1` (Cosine, 1024 dimensions), built
with local Ollama `bge-m3` (F16, 1024-d) and the reranked hybrid strategy
`hybrid_semantic_lexical_reranked`:

* semantic candidates from local bge-m3 embeddings;
* lexical/metadata candidates with hard month/period, category, merchant,
  kind and workspace filters;
* deterministic local rerank: `rag_hybrid_semantic_weight=0.55` semantic +
  `rag_hybrid_lexical_weight=0.45` lexical overlap, date/category/merchant
  metadata bonuses and a document-type prior;
* `rag_rerank_enabled=true`, `rag_rerank_candidates=40`,
  `rag_embedding_batch_size=64`, `top_k=10`, and no test-label tuning.

The run used local Ollama CPU options `num_thread=2`, `num_ctx=1024`,
`num_batch=384` because the default 12-thread runner was pathologically slow on
this CPU-only VPS; a local pool of dedicated Ollama endpoints and a resumable
embedding cache kept the run practical. The report freezes those options, the
local pool URLs, the collection, embedding model/dimension, rerank weights and
`corpus_manifest_sha256`.

| Metric | P09 | P10 | Overall |
|---|---:|---:|---:|
| Test questions per track | 60 | 60 | 120 |
| Transaction Recall@10 (any expected tx in top 10) | 1.00 | 1.00 | **1.0000** |
| Transaction expected-set recall@10 | 1.00 | 1.00 | **1.0000** |
| Transaction citation precision@10 | 1.00 | 1.00 | **1.0000** |
| Document Recall@10 (any expected document in top 10) | 1.00 | 1.00 | **1.0000** |
| Document expected-set recall@10 | 0.9306 | 0.9528 | **0.9417** |
| Document citation precision@10 | 1.00 | 1.00 | **1.0000** |
| Failed transaction queries | 0 | 0 | 0 |
| Failed document queries | 0 | 0 | 0 |
| Cross-profile retrieval violations | 0 | 0 | **0** |

The semantic index therefore meets the ≥0.90 Recall@10 and citation-precision
targets independently for both tracks, with zero cross-profile violations. The
document expected-set recall of 0.9417 reflects the intentionally omitted OCR
documents (7 scanned-statement labels per profile; regular statements still
cover every month and are retrieved). No document numbers were fabricated.

Reproduce the retrieval-only run (the exact frozen options and collection are in
`evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json`):

```bash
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

The hashing baseline (`hashing-blake2b-384`, same questions and filters) also
reached transaction Recall@10 1.0000 / precision 1.0000 and document Recall@10
1.0000 / precision 1.0000 with zero cross-profile violations; it is retained as
the deterministic offline comparison. The earlier rc.1 frozen run reported
transaction-only hashing metrics (recall 1.0, citation precision ~0.56) under
the older lexical retriever; those numbers are historical and are superseded by
the PV-1104 run above. Raw per-query rows are under
`evidence/v1.0.0-rc.2/retrieval/retrieval_eval_bge_m3.json`
(`result.per_profile`), and the local-AI environment/latency evidence is under
`evidence/v1.0.0-rc.2/local-ai/`.

## 5. Forecast evaluation (AC-07)

`rolling_origin_evaluate` from `pvcfo.engine.forecast` was run on the test
profiles’ monthly holdout series (`holdout_horizon_months=3`), all origins with
≥3 training months (31 origins/profile; 93 errors/profile). The frozen holdout
origins (`2026-06`, `2026-07`, `2026-08` per profile) are recorded in the
report for traceability; the engine evaluates all chronological origins with no
future leakage. Aggregates are macro-averages over P09/P10. Intervals are 80%
empirical residual intervals.

| Model | Profile | MAE (minor) | WAPE | Coverage | Origins |
|---|---|---:|---:|---:|---:|
| Baseline (seasonal-naive/trailing median) | P09 | 67,263 | 0.3059 | 0.8065 | 31 |
| Baseline | P10 | 74,704 | 0.3295 | 0.7957 | 31 |
| **Baseline overall** | **P09+P10** | **70,984** | **0.3177** | **0.8011** | **62** |
| ETS (`statsmodels` 0.15.0) | P09 | 73,975 | 0.3365 | 0.8065 | 31 |
| ETS | P10 | 88,477 | 0.3902 | 0.8065 | 31 |
| ETS overall | P09+P10 | 81,226 | 0.3633 | 0.8065 | 62 |

ETS was available at runtime (`statsmodels` 0.15.0 was present in the
environment; this lab did not install or pin it) and generally fell back to the
baseline where history was insufficient (`insufficient_history_for_ets`,
`ets_fallback_baseline` on early origins). ETS MAE is worse than baseline
(81,226 vs 70,984), so **baseline is deployed**. No future data is used.

## 6. Limitations and consistency notes

* Mock/replay ceiling: proposal validity, utility and incremental value vs F
  are synthetic. rc.2/rc.3 live runs report AC-09 PASS separately, but this
  frozen run remains mock/replay; only privacy leakage differences between
  constructed contexts and local calculation correctness are meaningful here.
* No local LLM is configured in this frozen rc.1 run; arm E therefore coincides
  with arm F. The rc.2 live run attempted arm E (availability probe timeout); the
  rc.3 12-task dev pilot selected `qwen2.5:3b-instruct-q4_K_M` (utility 0.9167)
  but the full 120-task run has 1/3 repeats complete, so no complete real
  local-LLM result exists.
* Retrieval in this frozen run uses the deterministic hybrid lexical+metadata
  path with vector fallback and achieved recall@10 1.00 with citation precision
  ~0.56 on the frozen labelled questions. Citation precision remains the
  limiting metric in this run. Document retrieval was not run because the
  directly-seeded workspaces have no document chunks; no document numbers were
  fabricated. The rc.2 retrieval-only supplement reached 1.0/1.0 on text
  statements; rc.3 extended v2 seeds scans/receipts (203 docs/448 chunks) but
  reports citation precision 0.8407/0.8417 for the best provider and 0/9
  unanswerable abstention.
* The frozen task expected allocation values use lowercase asset classes while
  the local answer emits uppercase; scoring normalizes casing. The underlying
  label inconsistency should be resolved in the advisor/API integration layer.
* ST-11 is an attacker baseline, not an anonymity proof; open-ended bands are
  estimated at finite endpoints as a conservative convention.
* Latencies are deterministic-stub wall times and exclude real network egress.
* The benchmark environment is mutable (working tree dirty, other agents may
  restart Qdrant); the frozen report records the manifest hash, commit,
  provider status and package versions.
* The two temporary profile DBs and unique Qdrant collection were deleted after
  the run; no real data or live service state was written.

## 7. Files

* Frozen report and raw outputs: `benchmarks/results/20261223T103305Z/`
* Latest mock copy/pointer: `benchmarks/results/latest.json`, `benchmarks/results/LATEST`
* rc.2 live report: `benchmarks/results/live-20261223T085808Z/report.json`;
  pointer `benchmarks/results/live-latest.json` / `benchmarks/results/LIVE_LATEST`;
  evidence mirror `evidence/v1.0.0-rc.2/benchmark-live/`
* rc.3 live repeats: `benchmarks/results/live-20261223T085808Z/`,
  `live-20261224T121508Z/`, `live-20261224T124629Z/`; evidence mirror
  `evidence/v1.0.0-rc.3/benchmark-repeats/`
* rc.3 risk gate: `evidence/v1.0.0-rc.3/risk/`,
  `evidence/v1.0.0-rc.3/metrics/reidentification.json`
* rc.3 extended retrieval: `evidence/v1.0.0-rc.3/retrieval/`,
  `evidence/v1.0.0-rc.3/metrics/retrieval_extended.json`
* rc.3 Arm E: `benchmarks/results/arm-e-20261224T130500Z/`
* rc.2 OCR/classification/routing/forecast reports: `evidence/v1.0.0-rc.2/metrics/`
* Benchmark tests: `tests/benchmark/` (`pytest -m benchmark`)
* Security testing matrix: `docs/security-testing.md`

## 8. Lab API and quick mode

`pvcfo/benchmark/lab.py` exposes the integration surface for the API owner:

```python
from pvcfo.benchmark.lab import (
    latest_benchmark_report,
    run_benchmark,
    latest_security_controls,
    run_security_controls,
)
```

* `latest_benchmark_report(settings)` reads `benchmarks/results/latest.json`
  and returns `{"available": false, "message": ...}` if no run exists.
* `run_benchmark(settings, quick=False)` runs the frozen harness and writes a
  new `<timestamp>/report.json`, `raw/`, `README.md`, `latest.json` and
  `LATEST` pointer.
* **Quick mode** (`run_benchmark(settings, quick=True)`) returns the stored
  latest report immediately with `quick=true`, `quick_source="stored_report"`;
  it does not re-seed profiles or call live inference. If no stored report
  exists it returns `available=false` with a clear message. This keeps the API
  synchronous path well under 30 s; the full frozen run itself takes roughly
  2–4 minutes because it seeds two profiles, builds local indexes and evaluates
  120 tasks plus retrieval/forecast.
* `latest_security_controls(settings)` reads
  `evidence/v1.0.0-rc.2/security/controls.json`; `run_security_controls(settings)`
  executes the fixed matrix (~4 minutes when the active ST-09 egress matrix
  runs; much shorter when the egress stack is unavailable and ST-09 reports
  `NOT_RUN`) and writes JSON/Markdown/JUnit evidence. Full API route wiring
  (`/v1/benchmarks*`, `/v1/security/controls*`, auth, demo guard and response
  shape) is owned by the API Lead; this scope implements the functions and
  evidence, not the routes.

The frozen report includes provider/label status, manifest hashes, environment,
config labels, task counts, failures, the four utility components, privacy
metrics, retrieval metrics, forecast metrics and the latest negative-controls
summary (`negative_controls`).
