# Privacy–Utility Benchmark Lab and Forecast Evaluation

This document records the methodology and the frozen run for **FR-19** (A–F
privacy–utility benchmark, AC-09/AC-10, ST-11 privacy baseline), the **FR-08**
retrieval evaluation and the **AC-07** forecast evaluation.

> **Status:** the frozen run below is **`mock/replay`** only. Live cloud
> inference is not configured (`live_cloud_enabled=false`, mock provider) and
> no local LLM is installed; therefore **AC-09 live evidence is BLOCKED**.
> The deterministic mock provider creates a utility ceiling effect and its
> proposal-validity numbers must not be reported as live model quality.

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
| Frozen run generated | `2026-12-22T20:22:37Z` |
| Report | `benchmarks/results/20261222T202237Z/report.json` (`latest.json` pointer/copy) |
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
outputs are `benchmarks/results/20261222T202237Z/raw/arm_{A..F}.jsonl` and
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
evidence: `live_status=BLOCKED`, `live_evidence=BLOCKED`. The utility ceiling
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

Method: local masked Qdrant index built from the seeded P09/P10 transactions in
a unique throwaway collection (`pvcfo_bench_*`, deleted after the run), queried
with the labelled question text, `top_k=10`, workspace filter and
`kind=transaction`. The current RAG module provides deterministic hybrid
lexical+metadata retrieval with vector-search fallback; the harness imports
that path (and the hashing embedder remains the configured 384-d embedder).
No test-label tuning is performed by the benchmark harness. Expected `tx_key`
maps to `external_tx_id` via `transactions.jsonl`; expected document keys map
to SHA-256 via `documents/documents.jsonl`.

| Metric | P09 | P10 | Overall |
|---|---:|---:|---:|
| Questions | 60 | 60 | 120 |
| Recall@10 (any expected tx in top 10) | 1.00 | 1.00 | **1.0000** |
| Expected-set recall@10 | 1.00 | 1.00 | **1.0000** |
| Citation precision@10 | 0.5539 | 0.5600 | **0.5569** |
| Failed queries | 0 | 0 | 0 |

Recall@10 is high because the labelled queries carry explicit month, merchant
and category signals that the deterministic hybrid lexical+metadata retriever
can use. Citation precision is lower (~0.56): top-10 often includes supporting
nearby transactions that fall outside the exact labelled expected set. These
numbers were obtained after the RAG owner added hybrid retrieval; the plain
vector-only path used in earlier runs was weaker. The benchmark reports the
current path honestly and did not tune on test labels. A complete rerun with a
different embedding provider or index configuration should re-measure both
metrics.

**Document recall: NOT_RUN.** Direct-seeded benchmark workspaces contain no
`Document`/`DocumentChunk` rows, so document retrieval was **not fabricated**
and is reported `NOT_RUN` with reason “Profile DB has no
Document/DocumentChunk rows”. The harness supports `--profile-db` (and checks
`data/pvcfo.db` by default) to index an ingestion-seeded workspace into a
throwaway Qdrant collection and evaluate document recall if those rows exist;
in this run they did not. Raw retrieval rows are in the report under
`metrics.retrieval.per_profile`.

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
  are synthetic; live cloud evidence for AC-09 remains BLOCKED. Only privacy
  leakage differences between constructed contexts and local calculation
  correctness are meaningful in this run.
* No local LLM is configured; arm E therefore coincides with arm F.
* Retrieval uses the current deterministic hybrid lexical+metadata path with
  vector fallback and achieved recall@10 1.00 with citation precision ~0.56 on
  the frozen labelled questions. Citation precision remains the limiting
  metric. Document retrieval was not run because the directly-seeded
  workspaces have no document chunks; no document numbers were fabricated.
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

* Frozen report and raw outputs: `benchmarks/results/20261222T202237Z/`
* Latest copy/pointer: `benchmarks/results/latest.json`, `benchmarks/results/LATEST`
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
  `evidence/v1.0.0-rc.1/security/controls.json`; `run_security_controls(settings)`
  executes the fast fixed matrix (~10–16 s) and writes JSON/Markdown/JUnit
  evidence. Full API route wiring (`/v1/benchmarks*`,
  `/v1/security/controls*`, auth, demo guard and response shape) is owned by
  the API Lead; this scope implements the functions and evidence, not the
  routes.

The frozen report includes provider/label status, manifest hashes, environment,
config labels, task counts, failures, the four utility components, privacy
metrics, retrieval metrics, forecast metrics and the latest negative-controls
summary (`negative_controls`).
