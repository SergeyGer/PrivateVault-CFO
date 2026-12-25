# Live Privacy–Utility Benchmark (PV-1105)

This document records the isolated **live** A–F privacy–utility benchmark that
supplements the frozen mock/replay report in [`docs/benchmark.md`](benchmark.md).
The mock/replay report remains the canonical deterministic FR-19 artifact; the
live run below is separate evidence and is labelled **live** throughout.

> **Run label:** `live` (real OpenRouter inference; arm E is blocked because the
> local-model availability probe timed out, with a prior E attempt preserved, so
> it is **not** counted as a local-LLM result).
> **Synthetic data only:** frozen `corpus_v1`, profiles `P09`/`P10`; no real PII.
> **Production runtime:** untouched. Arms A–C are benchmark-only policies and
> are sent directly to the allowlisted OpenRouter endpoint, never through the
> production Financial Privacy Gateway.
>
> **rc.3 update (PV-1205):** this page remains the rc.2 canonical live report.
> rc.3 adds two approved repeats and aggregates all three A–D/F runs with the
> canonical run; see [benchmark-live-repeats.md](benchmark-live-repeats.md) and
> `evidence/v1.0.0-rc.3/benchmark-repeats/`. All three pass AC-09; documented
> spend is **$4.15282928 of $5.00**, account residual $0.01252510. Arm E is still
> incomplete: a 12-task dev pilot selected `qwen2.5:3b-instruct-q4_K_M`
> (utility 0.9167), the 7B pilot did not complete, and the full 120-task run has
> 1/3 repeats complete. OpenRouter project-key ZDR verification is PASS/READY_FOR_CLOSURE.
>
> **Interpretation (PV-1304):** see
> [`benchmark-methodology.md`](benchmark-methodology.md) for the ceiling and
> oracle analysis. In this runner the intent, numeric and evidence components
> come from the deterministic local answer for every arm; only proposal
> feasibility is model-dependent. Deterministic F and strict-D both score 1.0
> in all three rc.3 repeats, while A/B/C are slightly below 1.0 because of
> invalid proposals. No paid cloud benchmark or multi-model comparison is
> initiated for rc.4.

## 1. Scope and isolation

| Item | Value |
|---|---|
| Release | `v1.0.0-rc.2` |
| Benchmark code | `pvcfo/benchmark/live.py`, `scripts/run_live_benchmark.py` |
| Frozen corpus | `datasets/synthetic/corpus_v1` (`corpus_v1`) |
| Manifest SHA-256 | `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2` |
| Canonical manifest SHA-256 | `63126003873afd90d5ce74c53e4dce4b113ce669d97f08c000ca2c5d5e0d5646` |
| Test profiles | `P09`, `P10` (profile-disjoint) |
| Tasks | 120 frozen advisory tasks, 6 intents × 2 profiles × 10 variants |
| Task sample | all 120 for every arm (frozen before any paid call) |
| Seeds | deterministic subset only if `--tasks-per-arm`/`--task-ids`; the run below used all 120 |

The live runner seeds two temporary SQLite databases and a uniquely named
Qdrant collection, evaluates the frozen tasks, and deletes the temporary state.
It does not modify `data/`, `.env`, the production gateway, policies, or the
shared stack. The production settings remain `cloud_provider=mock`,
`live_cloud_enabled=false`, `local_llm_provider=none`.

Arms A–C are **benchmark-only**:

* A (full synthetic context) intentionally contains seeded synthetic canaries
  and PII-shaped fixtures.
* B applies the existing deterministic `mask_outbound_context`.
* C uses the existing aggregate/ratio context.
* None of A, B, or C calls the production gateway, gateway policy, consent or
  capture/store path. They send synthetic benchmark contexts directly from the
  isolated runner to the explicitly allowlisted OpenRouter route.

Arm D uses the production Strict Hybrid compiler (`compile_outbound`) and the
canonical local validator (`validate_proposal`) as public helpers. Arm E calls
Ollama over loopback only. Arm F is the deterministic local answer/validator
path and makes no model call.

## 2. Arms

| Arm | Name | Outbound context / execution |
|---|---|---|
| A | Full Context | Synthetic-only raw P09/P10 profile context (accounts, transactions, documents, holdings, goals) plus task metadata to OpenRouter. |
| B | PII redaction | `mask_outbound_context` applied to the synthetic profile context; task metadata to OpenRouter. |
| C | Ratio masking | Aggregate/ratio context (monthly flows, category shares, ratios, totals, bands) plus task metadata; no raw free text or account identifiers; to OpenRouter. |
| D | Strict minimization | Production Strict Hybrid typed DTO from `compile_outbound`; fixed proposal template; to OpenRouter. |
| E | Real Local LLM | Local Ollama `qwen2.5:7b-instruct-q4_K_M` receiving the minimized ratio/task context; no cloud calls. |
| F | Deterministic No-LLM Baseline | Existing deterministic local answer and local proposal/validator path; no model call. |

All arms share the same task set, snapshot, local answer scoring, canonical
proposal validation, and utility rubric. Only the arm's outbound context and
proposal generation differ.

## 3. Frozen model/provider configuration

### 3.1 OpenRouter cloud model (arms A–D)

| Setting | Frozen value |
|---|---|
| Provider | OpenRouter Chat Completions (OpenAI-compatible) |
| Model | `openai/gpt-4.1-nano` |
| Model allowlist | `openai/gpt-4.1-nano` only |
| Provider allowlist | `azure` only |
| Endpoint verified before run | `Azure | openai/gpt-4.1-nano-2025-04-14` |
| Endpoint context length | 1,047,576 tokens |
| Routing | `only=["azure"]`, `allow_fallbacks=false`, `require_parameters=true`, `zdr=true`, `data_collection="deny"` |
| Temperature | `0` |
| Seed | `42` |
| Output cap | `max_completion_tokens=400` |
| Response format | `response_format={"type":"json_schema", ...}`, `strict=true` |
| Request schema | Strict-compatible sibling of `schemas/cloud_proposal.schema.json` |
| Canonical validation | `validate_proposal` against `schemas/cloud_proposal.schema.json` |
| Listed pricing | `$0.10/M` prompt, `$0.40/M` completion, `$0.03/M` cached input |
| Data policy note | The endpoint listing exposes no machine-verifiable ZDR flag; `zdr=true` and `data_collection=deny` are enforced as request routing filters. |

The provider requires a top-level JSON object schema without top-level
`allOf`/`anyOf`/`not`/`const`. The live runner therefore sends a strict-compatible
per-intent schema derived from the production contract (all fields required,
`additionalProperties=false`, enum-only identifiers, allocation plan for
`portfolio_scenario`) and validates the returned proposal against the full
canonical `validate_proposal` contract. This is recorded in the freeze/config.

### 3.2 Local Ollama model (arm E)

| Setting | Frozen value |
|---|---|
| Runtime | Ollama `0.40.25`, loopback `http://127.0.0.1:11434` |
| Model | `qwen2.5:7b-instruct-q4_K_M` |
| Digest | `eb180556ed65346a0245c93a23fccc0e772d0631ad1e252cae6cb06196ca8538` |
| Size | 4,683,076,291 bytes |
| Quantization / parameters | `Q4_K_M` / `7.62B` |
| Temperature / seed | `0` / `42` |
| Output cap | `num_predict=400` |
| Context cap | `num_ctx=8192` |
| Format | `format=<strict-compatible proposal schema>` |
| Keep-alive | `1h` |
| Network | Loopback only; no cloud egress |

### 3.3 Prompt template and digests

The fixed system prompt instructs the model to return only the proposal JSON
object, use the allowed enums, keep allocations numeric and summing to 100,
and respect the fixed risk-profile concentration and liquidity-reserve limits.
The user message is a fixed `PROFILE_CONTEXT_JSON`/`TASK_JSON` envelope.

Prompt bodies are not persisted. `freeze.json`, `config.json` and
`prompt_digests.json` record the template version, system-prompt SHA-256,
response-schema SHA-256, per-arm/task prompt SHA-256, context SHA-256, char
counts, and leakage counts. The prompt template is `pvcfo-live-proposal-v1`;
the response schema is frozen by digest in the run config.

## 4. Budget and stop controls

The live run is a paid run; the cap is a **hard** cap:

* `--max-cost-usd` (default and frozen at **$5.00**) is the total cap across
  all `benchmarks/results/live-*` ledgers, including this run and retries.
* `--max-paid-calls` (frozen at **600** paid HTTP attempts).
* Each paid attempt reserves its worst-case cost before the HTTP call using
  `max_completion_tokens=400` and a conservative `3.2` chars/token prompt
  estimate. A call is not started if the reservation would exceed the cap
  minus a `$0.05` safety buffer.
* Before each paid task the runner projects all remaining planned calls with
  the conservative estimator and stops with `PROJECTED_BUDGET_EXCEEDED` if the
  projected total would exceed the cap.
* Retries are charged to the same ledger. Actual cost comes from the
  OpenRouter per-response `usage.cost`; when absent, cost is derived from
  returned token counts and the frozen endpoint pricing.
* If spend or a projected total approaches the cap, the run stops, preserves
  partial raw records and the ledger, and reports exact coverage and stop
  reason.
* The pre-run plan for all 120 tasks estimated **$3.55 expected** and **$4.42
  conservative** (one call per cloud task, before prompt-cache discounts). The
  frozen full run recorded the actual spend in its report/ledger.

The plan was produced with `scripts/run_live_benchmark.py --plan` before the
first full-run paid call. A one-task/one-call smoke was then run on arm D to
verify connectivity, structured output, canonical validation and quality
before starting the full run.

## 5. Validation, scoring and metrics

Every generated proposal is normalized for enum casing and validated with the
existing `validate_proposal` against the local snapshot (and arm D's DTO).
Model-supplied numbers are never accepted as truth; target amounts and
constraints are recalculated locally. The existing deterministic local answer
(intent, numeric fields, evidence) is scored identically for all arms, reusing
`score_task`, `evidence_consistency`, and the frozen four-component rubric
(intent 0.25, numeric 0.25, proposal feasibility 0.25, evidence 0.25).

Reported metrics:

* utility, 95% bootstrap CI over tasks (1,000 resamples, seed `20261222`), and
  paired incremental utility vs F with a 95% CI;
* invalid-proposal counts and rejection rates;
* outbound canary/PII leakage events per arm (exact synthetic prompt content
  scan, not a log-only claim), response leakage, and canary leak rate;
* ST-11-like known-anchor reconstruction baseline from the existing privacy
  code (the standalone disclosure-budget probe is part of the mock/report path,
  not this live run);
* paid attempts, actual/estimated cost, token consumption, call counts,
  model/provider failures and retries;
* latency p50/p95 (model call; F local computation), end-to-end latency;
* per-intent and per-profile breakdowns, exact coverage, and stop reason;
* exact model/provider configuration and environment (CPU/RAM/Ollama details).

Arms A–C are benchmark-only and are contrasted with D/E/F only as constructed
contexts. No anonymity, unlinkability, or production-provider claim is made.

## 6. Reproduce

```bash
# 1. Cost/coverage plan; no paid inference:
.venv/bin/python scripts/run_live_benchmark.py --plan --json

# 2. One-task/one-call smoke (arm D, portfolio_scenario):
.venv/bin/python scripts/run_live_benchmark.py \
  --max-cost-usd 5.0 --tasks-per-arm 1 \
  --task-ids task-test-P09-portfolio_scenario-01 \
  --arms D --run-kind smoke --no-evidence --json

# 3. Full 120-task A–F run with the frozen cap:
.venv/bin/python scripts/run_live_benchmark.py \
  --max-cost-usd 5.0 --tasks-per-arm 120 --arms A,B,C,D,E,F \
  --run-kind full --json

# 4. Resume a preserved run; optionally retry final failed tasks:
.venv/bin/python scripts/run_live_benchmark.py --resume benchmarks/results/live-<timestamp> --retry-failed
```

The OpenRouter key is read from `.env` via `Settings` (`OPENROUTER_API_KEY`) and
is never printed, logged, frozen, or committed. The benchmark does not use
production gateway credentials or endpoints.

## 7. Results

Canonical run: `benchmarks/results/live-20261223T085808Z/` (final report
`2026-12-23T10:13:33Z`, after targeted A retry and E-only resume attempts); evidence mirror
`evidence/v1.0.0-rc.2/benchmark-live/`. **Spend: $1.400420 of the $5.00 cap**
(486 paid attempts; 480 `ok`, 6 transient transport errors; five tasks were
retried). The run stopped with reason `INCOMPLETE` because arm E did not
complete; A–D and F cover all 120 tasks each.

| Arm | Coverage | Utility (95% CI) | Proposal valid | Invalid proposals | Leakage events | Failures | p50 ms | Cost USD |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| A | 120/120 | 0.9896 (0.9792–0.9979) | 0.9583 | 5 | 2,820 | 0 | 1964.9 | 0.690418 |
| B | 120/120 | 0.9854 (0.9750–0.9938) | 0.9417 | 7 | 0 | 0 | 1748.3 | 0.690097 |
| C | 120/120 | 1.0000 | 1.0000 | 0 | 0 | 0 | 1003.7 | 0.009359 |
| D | 120/120 | 1.0000 | 1.0000 | 0 | 0 | 0 | 979.8 | 0.010547 |
| E | 0/120 | n/a (blocked) | n/a | 0 | not measured | blocked | n/a | 0.000000 |
| F | 120/120 | 1.0000 | 1.0000 | 0 | 0 | 0 | 1.3 | 0.000000 |

* **Arm E:** the real local Ollama model (`qwen2.5:7b-instruct-q4_K_M`,
  digest `eb1805…8538`, Q4_K_M) did not complete a single task. The local
  availability gate (a bounded 90 s chat probe) timed out under heavy host CPU
  contention, so the final report records `local_model_available=false`
  and E coverage **0/120**. A prior E attempt (two timeout attempts, 473 s) is
  preserved in `raw/retried_arm_E.jsonl`; no local-LLM utility is claimed.
* **Leakage:** A's 2,820 events are the synthetic canary/PII fixtures in its
  intentionally raw context; the measured B, C, D and F outbound contexts
  produced **0**. E was not executed, so its leakage is not measured. A's invalid
  proposals are 5/120 (validity 0.9583) and B's are 7/120 (0.9417); C, D and F
  produced no invalid proposals.
* **Retries:** the ledger counts every paid HTTP attempt, including transient
  failures that were retried. Final task failures are counted after retries;
  no final A–D/F task failure remains. E was blocked before execution (the
  earlier failed attempt is preserved in `raw/retried_arm_E.jsonl`).
* **Tokens and attempts:** A/B/C/D used 21,195,400 / 21,202,180 / 154,540 /
  75,340 prompt tokens and 8,104 / 7,891 / 7,363 / 7,532 completion tokens
  respectively (total 42,627,460 prompt and 30,890 completion). E/F used no
  tokens. The A/B context was repeated for 120 tasks; the last A paid call
  reported 178,048 cached prompt tokens out of 178,202, which is why actual
  cost was far below the pre-call worst-case reservations.
* **Per-intent/per-profile:** A utility is 0.9625 for `fx_exposure`, 0.9750 for
  `goal_feasibility`, and 1.0 for the other four intents; by profile it is
  0.9917 (P09) and 0.9875 (P10). D and F are 1.0 for every intent and profile.
  The full breakdowns (all arms, proposal validity, failures, leakage, cost,
  tokens) are in `report.json` / `metrics.json`.
* One direct strict-schema connectivity probe cost **$0.000103** outside the
  runner ledger; the failed canonical-schema attempt cost $0. The OpenRouter
  account usage at the final check was **$1.402480**, which may include other
  callers using the same key. All recorded spend remains far below the $5 cap.
* The mock/replay report in [`docs/benchmark.md`](benchmark.md) is unchanged and
  is not reused for these figures.

## 8. AC-09 / AC-10 assessment

* **AC-09: PASS (live).** Strict arm D utility **1.0000** is at least 90 % of
  full-context A utility **0.9896**; ratio **1.0105** (95% CI 1.0021–1.0213),
  with **120 paired tasks** and full A/D coverage (120/120 each). The evidence
  is live OpenRouter responses plus deterministic local scoring.
* **AC-10: BLOCKED.** The leakage gate passes for the arms actually measured
  (B, C, D and F outbound canary/PII events = 0); E was not executed, so E
  leakage is not measured and is not claimed zero. The local gate fails
  because **E (real local LLM) coverage is incomplete** (0/120). The pre-existing AC-10 definition — freezing high-risk
  reconstruction thresholds on the dev split and denying flagged held-out
  combinations — remains **PARTIAL** and is not supplied by this benchmark. The
  ST-11-like reconstruction baseline is reported (mean 4.56 pp over all bands,
  n=12; closed 10-pp bands n=2, 1.18 pp) but is not an anonymity proof.
  **rc.3 update:** the later frozen risk gate (PV-1203) provides the
  high-risk-threshold freeze/held-out denial evidence and the latest matrix
  records AC-10 PASS on it; the full Arm E run remains incomplete (1/3 repeats).
* **Spend** stayed at **$1.400420** for this run, below the $5.00 cap. The
  cumulative live ledger (including an earlier probe) is $1.400528.

## 9. Limitations

* The live run uses only the frozen synthetic corpus and two synthetic test
  profiles. It is not evidence about real customer data.
* Arms A–C are benchmark-only and intentionally non-production. A's leakage is
  synthetic by design; B–F must have zero outbound leakage for this synthetic
  test.
* Reusing the mock rubric means intent, numeric and evidence components come
  from the deterministic local engine for every arm; only proposal feasibility
  is model-dependent. Live model arms therefore cannot exceed F utility under
  this rubric and can only match it when proposals validate. This is a
  methodological limitation of comparability with the frozen mock report, not
  a claim that live models add no value. The full ceiling/oracle analysis is in
  [`benchmark-methodology.md`](benchmark-methodology.md).
* A single temperature-0 sample per task is used. Structured outputs and
  temperature 0 reduce but do not eliminate model nondeterminism.
* The live runner skips document seeding (OCR) and uses the transaction
  retrieval index for local answers; document-level retrieval/evidence is not
  part of this live run. The mock/replay harness remains the document-aware
  benchmark path.
* OpenRouter/Azure and local Ollama are external mutable services; the frozen
  endpoint, model digest, provider routing, pricing, and environment are
  recorded in the run config. The endpoint listing does not let this runner
  machine-verify ZDR beyond the routing request.
* ST-11 is an attacker baseline, not an anonymity proof. The existing AC-10
  threshold freeze and held-out high-risk denial gate remain separate,
  pre-existing gaps unless explicitly implemented.
* If a provider or local model is unavailable, the run preserves partial
  results and reports it as a blocker rather than substituting mock results.

## 10. Files

The canonical live run is
`benchmarks/results/live-20261223T085808Z/` (freeze, config, prompt digests,
ledger, raw per-arm JSONL including `retried_arm_*.jsonl`, logs, metrics,
report, README, checksums). The evidence mirror is
`evidence/v1.0.0-rc.2/benchmark-live/` with a manifest and checksums.
The mock/replay report remains under `benchmarks/results/<timestamp>/`; the live
run never overwrites `benchmarks/results/latest.json`.
