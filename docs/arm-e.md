# Arm E — local-only LLM benchmark (PV-1204 / PV-1302)

This document records the v1.0.0-rc.4 Arm E execution: the frozen 12-task DEV
pilot, the model selection, the 7B reference pilot, and three complete
120-task held-out repeats on a CPU-only host with dedicated loopback Ollama
instances. It supersedes the incomplete v1.0.0-rc.3 Arm E evidence (one of
three repeats, no 7B row). The rc.3 evidence at
`evidence/v1.0.0-rc.3/arm-e/` is preserved unchanged. It does not replace the
A–D/F live reports; those are owned by the live-repeat workstream.

> **Synthetic data only.** Tasks, profiles and canaries come from the frozen
> `corpus_v1` benchmark. Arm E is loopback-only: it does not call a cloud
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

The completed DEV pilot compares the two selection candidates on the 12 frozen
DEV tasks (P07/P08): `qwen2.5:3b-instruct-q4_K_M` and
`qwen3:4b-instruct-2507`. The intended 7B reference
(`qwen2.5:7b-instruct-q4_K_M`) was completed on the same 12 frozen DEV tasks
after the 3B selection was frozen; its row is a post-selection reference and
was not used to change the selected held-out model.

The selected model was frozen before any held-out call:

| Field | Frozen value |
|---|---|
| Model | `qwen2.5:3b-instruct-q4_K_M` |
| Digest | `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b` |
| Quantization | Q4_K_M |
| Loopback endpoints | repeat 1 & 2: `http://127.0.0.1:11435`; repeat 3: `http://127.0.0.1:11436` |
| Prompt template | `pvcfo-live-proposal-v1` (prompt digests SHA-256 bundle `b10224536d2bc92fdf34b96b3ccb541d99058b09679b4922cc9c64c5bcc2c4dd`) |
| Temperature / seed | `0` / `42` |
| Max output tokens | `256` |
| `num_ctx` / `num_thread` / `num_batch` | `2048` / `4` / `384` |
| Timeout / retries | `600 s` / `0` |
| Response schema | strict JSON schema (`cloud_proposal.schema.json`) |
| Task set | 120 frozen test tasks (P09/P10) |
| Arms | E (local Ollama) + F (deterministic baseline) |
| Cloud | disabled (`cloud_disabled=true`); no external fallback |
| Root freeze SHA-256 | `bb2f6dd05f585bdf11c5625ca3c7e454d39e980ab509f19f53c516d520d187ea` |
| Normalized inference config-core SHA-256 | `1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7` |
| Code | `3501e4aac911c8338d37d2146372ad36ee5e5627` (worktree dirty: `true`) |

The runner builds an in-memory settings copy with `openrouter_api_key=""` and
`live_cloud_enabled=false`; the OpenRouter client is never instantiated for E/F
runs. Each local call still uses exactly four threads, batch 384, context 2048,
temperature 0, seed 42, output limit 256, timeout 600 s, no retries and strict
schema. The root freeze was created in rc.3 and is preserved unchanged; each
repeat's own `freeze.json`/`config.json` records the actual loopback endpoint
and the same inference fields. The normalized inference config-core hash is
identical for every repeat; full per-repeat config hashes differ because they
include the loopback endpoint and per-run verification metadata.

## 3. DEV pilot (12 tasks, P07/P08)

| Model | Dev tasks | Utility | Proposal validity | E2E p50 (s) | Pooled tok/s | Failures/timeouts | CPU avg % | Mem peak MB |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| `qwen2.5:3b-instruct-q4_K_M` | 12/12 | **0.9167** | 0.6667 | 72.97 | 1.8891 | 0/0 | 75.27 | 2167.74 |
| `qwen3:4b-instruct-2507` | 11/12 | **0.6875** | 0.0000 | 125.66 | 1.5175 | 1/0 | 84.59 | 3271.23 |
| `qwen2.5:7b-instruct-q4_K_M` | 12 attempted, 9 ok | **0.6667** | 0.4167 | 51.29 | 3.1082 | 3/0 | 46.86 | 4907.29 |

Selection rule (applied to dev data only): highest mean utility (failures
scored 0), then higher proposal validity, then lower p50 end-to-end latency,
then higher pooled generation tok/s, then model name. Selection result:
**`qwen2.5:3b-instruct-q4_K_M`**. The full frozen config and per-model raw
JSONL are in the pilots' `pilot/` directory.

**7B reference pilot.** The `qwen2.5:7b-instruct-q4_K_M` row was completed on the same frozen 12 DEV tasks (P07/P08 only; no held-out P09/P10 tuning) and with the same strict schema, temperature 0, seed 42 and four-thread frozen config. It recorded 12/12 task records (9 successful; utility 0.666667, proposal validity 0.416667, e2e p50 51294.336 ms, pooled 3.1082 tok/s, CPU avg 46.86%, RSS peak 4907.29 MB, failures 3 (all `PROPOSAL_JSON_PARSE_ERROR`), timeouts 0). Before that row, bounded 7B attempts while the held-out repeats were running recorded evidence under host contention: attempt 1 timed out on `task-dev-P07-fx_exposure-01` at 600288.1344 ms (0 generated tokens; host CPU 96.57%, RSS peak 4824.4 MB); attempt 2 was aborted under contention before a task record. Its model digest is `eb180556ed65346a0245c93a23fccc0e772d0631ad1e252cae6cb06196ca8538`; it was run in an isolated root and imported without changing the frozen 3B selection.

## 4. Held-out execution, parallelization and resume

* Runner: `scripts/run_arm_e.py`, using the inner
  `live.run_live_benchmark` with arms E,F and `include_retrieval=false`.
* Each task is appended to `raw/arm_E.jsonl` (and F to `raw/arm_F.jsonl`) with
  `flush` + `fsync`; a resumed run skips completed task ids and re-verifies the
  frozen config, task ids and prompt digests.
* Repeats use separate roots under
  `repeats/repeat-N/live-<timestamp>/`; each repeat reuses the same frozen
  model/config and the same 120 task ids. No repeat is silently substituted.
* Repeat 1 was preserved complete from rc.3. Repeat 2 resumed its rc.3
  F-only partial checkpoint (38 F records, 0 E records) to 120/120 E and
  120/120 F. Repeat 3 was started fresh; it ran concurrently with repeat 2 on
  a second dedicated loopback Ollama instance.
* Parallel workers used separate dedicated local Ollama instances on
  `127.0.0.1:11435` and `127.0.0.1:11436` (repeat 2/3), each with
  `OLLAMA_NUM_PARALLEL=1`, and the same frozen per-call config (4 threads
  each). At most three 4-thread local workers ran at once (12 threads total),
  including the 7B reference attempt; the host has 12 vCPU. The worker
  processes have separate repeat roots and checkpoint files; only the loopback
  port differs for repeat 3. No task id, prompt, model, rubric, scoring or
  config was changed for speed.
* Prompt bodies are not stored; `prompt_digests.json` stores SHA-256 digests,
  character counts and leakage counts.
* Resource sampling reads `/proc`: host CPU utilization, system memory and the
  RSS of the dedicated Ollama process tree, sampled once per second per call.
* The 7B reference pilot ran in an isolated root with its own dedicated
  endpoint (`127.0.0.1:11437`) and the same frozen inference settings.

## 5. Held-out results

| Repeat | Status | E/F records | Utility | 95% CI | Proposal valid | Failures | Leakage | p50/p95 e2e ms | Gen tok/s pooled | CPU avg % | Mem peak MB |
|---|---|---:|---:|---|---:|---:|---:|---|---:|---:|---:|
| 1 | COMPLETED | 120/120 | 0.8938 | 0.872917–0.914583 | 0.5750 | 0 | 0 | 55639.397/106189.833 | 2.2405 | 62.07 | 2170.96 |
| 2 | COMPLETED | 120/120 | 0.8542 | 0.831250–0.875000 | 0.4167 | 0 | 0 | 48029.974/129216.699 | 2.4853 | 84.81 | 2171.90 |
| 3 | COMPLETED | 120/120 | 0.8542 | 0.831250–0.875000 | 0.4167 | 0 | 0 | 47683.112/104971.496 | 2.5905 | 85.34 | 2171.09 |

Across the three repeats, E completed 120/120 unique tasks in 3/3 full repeats (coverage 1.0; repeat coverage 1.0). Pooled utility mean is **0.867361** (95% CI 0.854167–0.879861); proposal validity 0.469444; failures 0; outbound leakage 0 (response-side detector events 192); token counts 465114 prompt / 46914 generated; prompt-eval mean 5914.128 ms; generation 2.4332 tok/s pooled; e2e p50/p95 50990.431/109379.691 ms; CPU avg 77.41%; Ollama RSS peak 2171.9 MB. The deterministic Arm F baseline is 1.0 (360 records), so the paired incremental value of E over F is -0.132639.

The compact machine-readable summary is
`evidence/v1.0.0-rc.4/metrics/arm_e_summary.json` (also in
`evidence/v1.0.0-rc.4/arm-e/arm_e_summary.json`). It contains `model`,
`model_digest`, `pilot_models_evaluated`, `pilot_7b`, `model_selected_on_dev`,
`dev_pilot_tasks`, `heldout_tasks_total`, `heldout_tasks_completed`,
`repeats_completed`, `repeats_required`, `coverage`, `repeat_coverage`,
per-repeat utility/CI, utility mean/CI, leakage, proposal validity,
`validity_analysis`, token counts, prompt-eval ms, generation tok/s, e2e
p50/p95, CPU/RAM, failures, `integrity`, `local_only`,
`external_fallback_used`, `generated_at`, `commit` and `limitations`.

## 6. E proposal validity (0.575) and safe rejection analysis

Repeat 1 had proposal validity **0.575**: 69 valid and 51 invalid proposals
out of 120. All 120 raw responses were received and parsed as JSON objects;
there were **0 JSON-parse failures** and **0 provider/transport failures**.
The 51 invalid proposals break down as:

* **41 schema-contract rejections** (`PROPOSAL_SCHEMA_INVALID`), all due to
  `uniqueItems` violations: duplicate array entries. Record-level duplicate
  fields: `reason_codes` 38 records, `candidate_actions` 9 records,
  `scenario_ids` 7 records (some records have duplicates in more than one
  array). There were no missing-field, wrong-type, enum or additional-property
  violations.
* **10 allocation-sum rejections** (`ALLOCATION_SUM_INVALID`): allocation plans
  did not sum to 100% within the configured tolerance.

**Raw model quality versus final system quality.** Raw proposal validity is
0.575, but the final Arm E utility on repeat 1 is **0.89375** (95% CI
0.872917–0.914583). The reason is that the rubric has four components:
intent, numeric, proposal feasibility and evidence consistency. Only the
proposal component depends on the model proposal. For all 51 invalid
proposals the validated proposal component scores **0.0**, while the
intent, numeric and evidence components remain **1.0** because they are
computed by the deterministic local engine, never copied from the model.
Thus 0.89375 = 0.75 + 0.25 × 0.575. Valid proposals (69) have utility 1.0;
invalid proposals (51) have utility 0.75.

**Validator safety evidence.**

* All 51 invalid proposals were rejected by `validate_proposal`; all 51 have
  `proposal_validation.valid=false` and `proposal_score=0.0`.
* `invalid_accepted_as_truth = 0`: none of the invalid proposals was accepted
  or repaired as truth.
* Numeric consistency: all 51 invalid-proposal records have numeric score 1.0
  and evidence score 1.0; numeric values come from the deterministic
  calculation over the local snapshot, while target allocation amounts are
  recalculated locally by the validator, not taken from model prose.
* The deterministic Arm F baseline on the same tasks is 1.0 (120/120); the
  paired incremental value of E over F is -0.10625, entirely attributable to
  the optional proposal component. F is a separate deterministic
  baseline/fallback path, not a silent repair that hides invalid E proposals.
* **No user-visible system degradation:** invalid raw proposals do not corrupt
  the final numeric or evidence answer; they are dropped and only the optional
  proposal-feasibility component is lost. The benchmark reports this loss
  transparently rather than treating invalid output as truth.

Across all three complete repeats, 169/360 proposals were valid (0.469444)
and 191 were invalid. Combined invalid reasons: JSON parse 0, provider/transport
0, schema contract 157, allocation sum 34, not-object 0. All invalid proposals
were rejected: true; invalid accepted as truth: 0; invalid with numeric score
1.0: 191 of 191. Combined raw-vs-final: raw validity 0.469444, final Arm E
utility 0.867361, deterministic components mean 1.0, F deterministic utility
1.0. The same failure modes recur (see `validity_analysis` in the summary).

## 7. Failure analysis

* Held-out repeats: 0 final E failures across 360 E records; checkpoint integrity for all three repeats is True.
* DEV 4B pilot: 1 failure (`PROPOSAL_JSON_PARSE_ERROR`); it was not selected.
* 7B reference: final row failures 3 (all `PROPOSAL_JSON_PARSE_ERROR`), timeouts 0; prior bounded attempts are recorded in the evidence (attempt 1: 600 s timeout on `task-dev-P07-fx_exposure-01`; attempt 2: aborted under contention before a record).
* No invalid proposal was accepted as truth; all were rejected by the deterministic validator, and numeric/evidence scores remained 1.0 for invalid-proposal tasks. There is no user-visible numeric or evidence degradation from invalid raw proposals.

## 8. Integrity and verification

* Root freeze SHA-256: `bb2f6dd05f585bdf11c5625ca3c7e454d39e980ab509f19f53c516d520d187ea`.
* Normalized inference config-core SHA-256: `1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7`; all repeats match: True; per-repeat hashes: `{'1': '1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7', '2': '1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7', '3': '1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7'}`.
* Model digests by repeat: `{'1': '357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b', '2': '357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b', '3': '357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b'}`; all match root: True. 7B digest: `eb180556ed65346a0245c93a23fccc0e772d0631ad1e252cae6cb06196ca8538`.
* Prompt digests by repeat: `{'1': 'c33857ebd50991d3b5be8709c1be8a0fd5327077527c470f62cd79e1b9b56c74', '2': 'c33857ebd50991d3b5be8709c1be8a0fd5327077527c470f62cd79e1b9b56c74', '3': 'c33857ebd50991d3b5be8709c1be8a0fd5327077527c470f62cd79e1b9b56c74'}`; consistent across repeats: True. The rc.3 root freeze records `b10224536d2bc92fdf34b96b3ccb541d99058b09679b4922cc9c64c5bcc2c4dd` because its prompt bundle was hashed in corpus order; the same 120 task ids and per-task prompt specs are identical, and all repeats share the actual stratified-order digest. This is an ordering-only metadata artifact preserved rather than rewritten.
* Loopback endpoints: `{'1': 'http://127.0.0.1:11435', '2': 'http://127.0.0.1:11435', '3': 'http://127.0.0.1:11436'}`; only the port differs for repeat 3 (normalized config-core identical).
* Checkpoint integrity: all repeats complete and expected task ids present = True; no duplicate/missing task ids; repeat 2 successfully resumed the rc.3 F-only partial checkpoint.
* Local-only/no paid: no external fallback = True; no paid calls = True; all E provider=ollama = True; provider_live=false; actual cost=0; provider_attempts.total_paid_attempts=0.
* Evidence checksums and manifest cover all files; `checksums.sha256` verifies from the evidence root. The rc.3 evidence tree was not modified.

The evidence directory contains raw per-task JSONL, prompt digests, configs,
freezes, logs, model modelfile/digest, checksums and manifest. The rc.3
evidence and the rc.3 benchmark root's original repeat-1 artifacts are
preserved; no rc.3 evidence file was edited.

## 9. Limitations

* CPU-only shared host (no GPU); each call used 4 request threads on a
  dedicated loopback Ollama instance while other agents ran OCR/retrieval/cloud
  work. Repeats 2 and 3 ran concurrently on separate dedicated ports.
* Small local models (3B–7B) can emit schema-invalid or low-quality proposals;
  invalid outputs are scored as failures, never repaired or treated as truth.
* Temperature 0 reduces but does not eliminate model stochasticity; repeats
  are required to estimate variance.
* Prompts are represented by SHA-256 digests only; raw prompt bodies are not
  stored.
* Arm E is local-only (no cloud fallback); Arm F deterministic baseline is
  included for paired utility comparison.
* The 7B dev row is a post-selection reference run on the same frozen DEV
  tasks; it was not used to re-select or change the frozen 3B held-out model.
* Parallel repeats used different loopback ports. Only `base_url` differs from
  the root freeze; model digest, prompt, tasks, rubric, sampling, context,
  thread/batch, timeout, retries and strict schema are identical (verified by
  the normalized config-core hash).
* The rc.3 root freeze records the 120 prompt specs in corpus order (digest
  `b1022453…`), while the runner executed the same task set in stratified order
  (digest `c33857eb…`); the task set and every per-task prompt spec are
  identical, and all three repeats share the actual `c33857eb…` prompt digest.
  This ordering-only metadata artifact is preserved honestly; the rc.3 evidence
  root freeze is not rewritten, and all per-repeat configs/freezes are
  internally consistent.

## 10. Reproduction

```bash
# Dedicated local-only Ollama instances (one per parallel repeat)
OLLAMA_HOST=127.0.0.1:11435 OLLAMA_MODELS=/usr/share/ollama/.ollama/models \
  OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
OLLAMA_HOST=127.0.0.1:11436 OLLAMA_MODELS=/usr/share/ollama/.ollama/models \
  OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve
OLLAMA_HOST=127.0.0.1:11437 OLLAMA_MODELS=/usr/share/ollama/.ollama/models \
  OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 ollama serve

# Dev pilot (P07/P08 only)
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z \
  --pilot-models qwen2.5:3b-instruct-q4_K_M,qwen3:4b-instruct-2507 \
  --local-base-url http://127.0.0.1:11435

# Held-out repeats, resumable; repeat 2 resumes its checkpoint and repeat 3
# uses the second dedicated loopback port.
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z --resume --repeats 3 \
  --repeat-index 2 --local-base-url http://127.0.0.1:11435
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z --resume --repeats 3 \
  --repeat-index 3 --allow-endpoint-variation \
  --local-base-url http://127.0.0.1:11436

# 7B reference pilot on the same frozen DEV tasks, then import without
# changing the selection.
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-7b-dev-20261224-c \
  --pilot-models qwen2.5:7b-instruct-q4_K_M \
  --local-base-url http://127.0.0.1:11437
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z --resume \
  --import-reference-pilot-root benchmarks/results/arm-e-7b-dev-20261224-c

# Assemble rc.4 evidence from the completed repeats and 7B pilot.
.venv/bin/python scripts/run_arm_e.py \
  --root benchmarks/results/arm-e-20261224T130500Z --resume \
  --assemble-evidence --local-base-url http://127.0.0.1:11435
```

Tests and lint:

```bash
.venv/bin/ruff check pvcfo/benchmark/live.py pvcfo/benchmark/arm_e.py \
  pvcfo/benchmark/resources.py scripts/run_arm_e.py scripts/run_live_benchmark.py \
  tests/benchmark/test_arm_e.py
.venv/bin/python -m pytest tests/benchmark/test_arm_e.py -q
.venv/bin/python -m pytest tests/benchmark/test_live_benchmark.py -q
```

## 11. Artifacts

* Results: `benchmarks/results/arm-e-20261224T130500Z/` (pilot, freeze,
  repeats 1–3, logs, raw JSONL).
* 7B reference pilot: `benchmarks/results/arm-e-7b-dev-20261224-c/`.
* Evidence: `evidence/v1.0.0-rc.4/arm-e/` (`README.md`, summary, freeze,
  model modelfile/digest, pilot reports including 7B, per-repeat reports and
  raw JSONL, logs, checksums, manifest) and
  `evidence/v1.0.0-rc.4/metrics/arm_e_summary.json`.
* Preserved rc.3 evidence: `evidence/v1.0.0-rc.3/arm-e/` (immutable).
