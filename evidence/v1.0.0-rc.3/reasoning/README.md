# PV-1206 advanced financial-reasoning benchmark evidence

> **Separate research benchmark.** This is **not** the frozen acceptance benchmark
> and it does **not** alter AC-09/AC-10 or any release gate. Synthetic data only.
> Local Ollama only; no cloud or paid calls; no external fallback.

- Generated: `2026-12-24T15:13:56Z`
- Tasks: **40** (20 dev, 20 heldout)
- Run status: **PARTIAL** (local LLM completed 21/40)
- Model: `qwen2.5:3b-instruct-q4_K_M` (digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`)
- Local-only: `True`; external fallback used: `False`

## Scores

| Arm | Mean score | Coverage | Evidence precision | Evidence recall |
|---|---:|---:|---:|---:|
| deterministic_baseline | 1.0000 | 1.0000 | 1.0000 | 0.9833 |
| local_llm | 0.3989 | 0.5250 | 0.8571 | 0.7619 |
| hybrid | 0.9407 | 0.5250 | 1.0000 | 1.0000 |

- Local-LLM requests: 22; completed: 21; timeouts: 0; failures: 1.
- Local-LLM coverage: **0.5250**

## Incremental value

- `local_llm_vs_deterministic`: paired tasks 21, delta -0.601132, wins 0, losses 20, ties 1.
- `hybrid_vs_deterministic`: paired tasks 21, delta -0.059274, wins 0, losses 7, ties 14.

## Files

- `raw/deterministic_baseline.jsonl` - deterministic engine responses and scores
- `raw/local_llm.jsonl` - raw local model responses, failures and timeouts
- `raw/hybrid.jsonl` - deterministic+LLM hybrid responses and scores
- `scores.json` - per-task atomic criteria results
- `task_manifest.json`, `task_rubric.json`, `tasks.sha256` - frozen dataset snapshot
- `config.json`, `freeze.json` - frozen model/run configuration
- `report.json` - full detailed report
- `checksums.sha256` - SHA-256 of evidence files

## Limitations

- Separate research benchmark; NOT a replacement for the frozen acceptance benchmark and not used to alter AC-09/AC-10.
- The deterministic baseline receives the typed task reference and uses the local engine; the local LLM receives only the natural-language prompt plus a minimized evidence context. This tests incremental analytical value, not NLU parity.
- The local LLM is a small quantized model running on CPU; latency, truncation and short-answer quality reflect that constraint and shared CPU contention.
- Scoring is deterministic and rubric-based; explanation quality uses keyword heuristics, not an LLM judge or semantic evaluation.
- Expected answers and the rubric were authored on dev; held-out expected answers were computed programmatically from the frozen corpus without tuning prompts on held-out LLM results.
- Synthetic data only; no cloud or paid calls; no external fallback provider.
- No statistical significance, calibrated confidence or production-quality claim is made from this research benchmark.
- Local-LLM coverage is partial: 21/40 completed, 1 failed, 18 not attempted, 0 timeout(s). Coverage is 0.5250; scores use completed tasks only and must not be read as full-set results.
