# Arm E — local-only LLM benchmark (PV-1204)

This draft documents the v1.0.0-rc.3 Arm E execution: a frozen 12-task DEV
pilot, model selection, and repeated held-out runs of the 120-task P09/P10
split on a CPU-only host with a dedicated local Ollama instance. It does not
replace the A–D/F live reports; those are owned by the live-repeat work.

> **Synthetic data only.** Tasks, profiles and canaries come from the frozen
> `corpus_v1` benchmark. Arm E is loopback-only and does not call a cloud
> provider, does not use cloud fallback, and does not read the OpenRouter key.

## 1. Scope and split discipline

The frozen `datasets/synthetic/corpus_v1/splits.json` assigns:

| Split | Profiles | Advisory tasks |
|---|---|---:|
| train | P01–P06 | 0 |
| dev | P07, P08 | 24 |
| held-out test | P09, P10 | 120 |

The brief mentioned P03/P04 as possible DEV profiles, but the frozen split
manifest classifies P03/P04 as **train** and P07/P08 as **dev**. To avoid
tuning on train or held-out data, the pilot uses the frozen dev profiles
(P07/P08) only. The 12-task pilot is deterministic: one task per
`(profile, intent)` stratum, taking the lexicographically first `task_id` in
each stratum. Held-out P09/P10 tasks are never read by the selection code and
are run only after the model/config freeze.

## 2. Models and frozen configuration

The DEV pilot compared two completed candidates on the 12 frozen DEV tasks
(P07/P08): `qwen2.5:3b-instruct-q4_K_M` and `qwen3:4b-instruct-2507`. The intended
7B reference did not complete a dev row; see the 7B limitation below. Both
completed candidates used the same prompt, strict schema, temperature 0, seed 42
and local-only runner.

The selected model was frozen before any held-out call:

| Field | Frozen value |
|---|---|
| Model | `qwen2.5:3b-instruct-q4_K_M` |
| Digest | `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b` |
| Quantization | Q4_K_M |
| Local base URL | `http://127.0.0.1:11435` (dedicated instance) |
| Prompt template | `pvcfo-live-proposal-v1` (prompt digest bundle SHA-256 `b10224536d2bc92fdf34b96b3ccb541d99058b09679b4922cc9c64c5bcc2c4dd`) |
| Temperature / seed | `0` / `42` |
| Max output tokens | `256` |
| `num_ctx` / `num_thread` / `num_batch` | `2048` / `4` / `384` |
| Timeout / retries | `600 s` / `0` |
| Response schema | strict JSON schema (`cloud_proposal.schema.json`) |
| Task set | 120 frozen test tasks (P09/P10) |
| Arms | E (local Ollama) + F (deterministic baseline) |
| Cloud | disabled (`cloud_disabled=true`); no external fallback |
| Code | `86a74f7e24218f10043d794e78651232190a018e` (worktree dirty `true`) |

The runner builds an in-memory settings copy with `openrouter_api_key=""` and
`live_cloud_enabled=false`; the OpenRouter client is never instantiated for E/F
runs. The dedicated Ollama server was started on `127.0.0.1:11435` with
`OLLAMA_NUM_PARALLEL=1` and the existing model blob store.

## 3. DEV pilot (12 tasks, P07/P08)

| Model | Dev tasks | Utility | Proposal validity | E2E p50 (s) | Pooled tok/s | 7B comparison |
|---|---:|---:|---:|---:|---:|---|
| `qwen2.5:3b-instruct-q4_K_M` | 12 | **0.9167** | 0.6667 | 72.97 | 1.8891 | selected |
| `qwen3:4b-instruct-2507` | 12 | 0.6875 | 0.0000 | 125.66 | 1.5175 | not selected |
| `qwen2.5:7b-instruct-q4_K_M` | 0 | — | — | — | — | not completed (gap) |

Selection rule (applied to dev data only): highest mean utility (failures
scored 0), then higher proposal validity, then lower p50 end-to-end latency,
then higher pooled generation tok/s, then model name. Selection result:
**`qwen2.5:3b-instruct-q4_K_M`**. The full frozen config and per-model raw JSONL are in the
pilots' `pilot/` directory.

**7B limitation.** `qwen2.5:7b-instruct-q4_K_M` was the intended baseline. In
rc.2 its bounded availability probe timed out under shared CPU contention; in
rc.3 an in-flight 7B dev-pilot attempt was terminated by the coordinating
agent before it produced a task record. It therefore has no 12-task dev row in
this report and was not selected or used for held-out. The comparison that did
complete is P07/P08 dev pilot: 3B vs 4B. This is an honest gap, not a claimed
7B result.

## 4. Held-out execution, resume and repeats

* Runner: `scripts/run_arm_e.py`, using the inner
  `live.run_live_benchmark` with arms E,F and `include_retrieval=false`.
* Each task is appended to `raw/arm_E.jsonl` (and F to `raw/arm_F.jsonl`) with
  `flush` + `fsync`; a resumed run skips completed task ids and re-verifies the
  frozen config, task ids and prompt digests.
* Repeats use separate roots under
  `repeats/repeat-N/live-<timestamp>/`; each repeat reuses the same frozen
  model/config and the same 120 task ids. No repeat is silently substituted.
* Prompt bodies are not stored; `prompt_digests.json` stores SHA-256 digests,
  character counts and leakage counts.
* Resource sampling reads `/proc`: host CPU utilization, system memory and the
  RSS of the dedicated Ollama process tree, sampled once per second per call.

## 5. Held-out results

| Repeat | Status | E/F records | Utility | Proposal valid | Failures | Leakage | p50/p95 e2e ms | Gen tok/s pooled | CPU avg % | Mem peak MB |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|---:|
| 1 | COMPLETED | 120/120 | 0.89375 | 0.575 | 0 | 0 | 55639.397/106189.833 | 2.2405 | 62.07 | 2170.96 |
| 2 | PARTIAL | 0/38 | 0.0 | 0.0 | 0 | 0 | 0.0/0.0 | None | None | None |
| 3 | NOT_STARTED | None/None | None | None | None | None | None/None | None | None | None |

Across the records present, Arm E completed 120/120 unique held-out tasks in 1/3 full repeats (coverage 0.333333). Coverage is 0.333333: the required 120×3 matrix is **not** complete; the figures below are partial and must not be reported as a completed three-repeat Arm E. Pooled utility 0.89375 (95% CI [0.872917, 0.914583]), proposal validity 0.575, outbound leakage 0, failures 0, prompt tokens 155038, generated tokens 15104, prompt-eval mean 5183.855 ms, generation 2.2405 tok/s pooled, e2e p50/p95 55639.397/106189.833 ms, CPU avg 62.07%, peak Ollama RSS 2170.96 MB.

The compact machine-readable summary is
`evidence/v1.0.0-rc.3/arm-e/arm_e_summary.json` (also at the run root). It
contains `model`, `model_digest`, `pilot_models_evaluated`,
`model_selected_on_dev`, `dev_pilot_tasks`, `heldout_tasks_total`,
`heldout_tasks_completed`, `repeats_completed`, `repeats_required`, `coverage`,
utility mean/CI, leakage, proposal validity, token counts, prompt-eval ms,
generation tok/s, e2e p50/p95, CPU/RAM, failures, `local_only`,
`external_fallback_used`, `generated_at`, `commit` and `limitations`.

## 6. Leakage, validity and paired baseline

* Outbound leakage for E is measured on the ratio context and task metadata
  with the seeded synthetic canaries and PII detector. Outbound leakage events across held-out E records: 0. Response-side detector events (reported separately): 64. No seeded canary was observed in the E outbound ratio context in the dev pilot; the detector's response-side SWIFT false positives on uppercase enum-like tokens are not canary leaks.
* Arm F is the deterministic baseline (no model call). Arm F completed 120 records with utility 1.0 and coverage as reported per repeat; the paired incremental value of E over F is -0.10625.
* Proposal validity is the deterministic validator's acceptance rate; invalid
  JSON/schema proposals are scored as failures of the proposal component, not
  repaired or accepted as truth.
* Response leakage is reported separately from outbound leakage; the local
  model can emit generic enum-like uppercase tokens that trigger detector
  false positives without any context canary being present.

## 7. Limitations

- CPU-only shared host (no GPU); throughput measured with 4 request threads on a dedicated Ollama instance while other agents ran OCR/retrieval/cloud repeats.
- Small local models (3B-4B) can emit schema-invalid or low-quality proposals; invalid outputs are scored as failures, never repaired or treated as truth.
- Temperature 0 reduces but does not eliminate model stochasticity; repeats are required to estimate variance.
- Prompts are represented by SHA-256 digests only; raw prompt bodies are not stored.
- Arm E is local-only (no cloud fallback); Arm F deterministic baseline is included for paired utility comparison.
- The qwen2.5:7b-instruct-q4_K_M dev-pilot baseline did not produce a 12-task row in this rc.3 attempt: its in-flight dev run was killed under host CPU contention before a task record, consistent with the rc.2 90s availability probe timeout. It was not selected or used on held-out; only the completed 3B/4B dev rows are claimed.
- Only 1 of 3 full 120-task repeats have complete records; coverage is not 1.0.

## 8. Reproduction

```bash
# dedicated local-only Ollama (already running in this environment)
OLLAMA_HOST=127.0.0.1:11435 OLLAMA_MODELS=/usr/share/ollama/.ollama/models \
  OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve

# dev pilot for the three candidate models (P07/P08 only)
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z \
  --pilot-models qwen2.5:3b-instruct-q4_K_M,qwen3:4b-instruct-2507,qwen2.5:7b-instruct-q4_K_M \
  --local-base-url http://127.0.0.1:11435

# held-out repeats, resumable; repeat until desired coverage
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z --resume --repeats 3 \
  --local-base-url http://127.0.0.1:11435

# assemble evidence from whatever repeats completed (does not invent coverage)
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z --resume --assemble-evidence
```

Tests and lint:

```bash
.venv/bin/ruff check pvcfo/benchmark/live.py pvcfo/benchmark/arm_e.py \
  pvcfo/benchmark/resources.py scripts/run_arm_e.py scripts/run_live_benchmark.py \
  tests/benchmark/test_arm_e.py
.venv/bin/python -m pytest tests/benchmark/test_arm_e.py -q
.venv/bin/python -m pytest tests/benchmark/test_live_benchmark.py -q
```

## 9. Artifacts

* Results: `benchmarks/results/arm-e-20261224T130500Z/` (pilot, freeze,
  repeats, logs, raw JSONL).
* Evidence: `evidence/v1.0.0-rc.3/arm-e/` (`README.md`, config/freeze,
  model modelfile/digest, pilot and per-repeat reports, raw JSONL, logs,
  checksums, manifest).
