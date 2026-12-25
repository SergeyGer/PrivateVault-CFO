# PrivateVault CFO — Arm E (local-only LLM) — v1.0.0-rc.4

- Generated: `2026-12-24T19:12:31Z`
- Model selected on dev: `qwen2.5:3b-instruct-q4_K_M`
- Model run on held-out: `qwen2.5:3b-instruct-q4_K_M` (digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`)
- Dev pilot tasks: 12 (P07/P08 split, no P09/P10 tuning)
- 7B dev reference: attempted=12/12, completed=9, utility=0.666667, validity=0.416667, p50=51294.336 ms, failures=3 {'PROPOSAL_JSON_PARSE_ERROR': 3}
- Held-out tasks: 120/120 unique tasks with a completed run
- Repeats completed: 3/3
- Coverage (completed task×repeat cells): 1.0; repeat coverage: 1.0
- Utility mean / 95% CI: 0.867361 / [0.854167, 0.879861]
- Proposal validity: 0.469444 (191 invalid proposals)
- Leakage events (outbound E/F): 0
- Tokens prompt/generated: 465114 / 46914
- Prompt-eval mean ms: 5914.128
- Generation tok/s (mean/pooled): 2.9211 / 2.4332
- E2E latency p50/p95 ms: 50990.431 / 109379.691
- CPU avg / Ollama RSS peak MB: 77.41 / 2171.9
- Failures: 0
- Local-only: True; external fallback used: False; no paid calls: True
- Commit: `3501e4aac911c8338d37d2146372ad36ee5e5627` (worktree dirty: True)

## Method

1. Built a frozen 12-task DEV pilot from the corpus dev split (P07/P08), one
   task per (profile, intent); held-out P09/P10 was not loaded for selection.
2. Evaluated quantized 3B/4B local models with the same frozen rubric, strict
   JSON schema, temperature 0, seed 42 and local-only runner. The 7B reference
   row was completed afterwards on the same frozen 12 DEV tasks as a
   post-selection comparison; it did not change the frozen 3B selection.
3. Selected the model on dev utility (tie-breaks: proposal validity, p50 e2e,
   pooled generation tok/s, model name) and froze the config.
4. Ran the full 120-task held-out test split with the selected model and
   Arm F deterministic baseline; each task was appended to JSONL immediately.
5. Completed 3 full repeats with the same frozen model/config. Repeats 2 and
   3 were parallelized with separate dedicated loopback Ollama instances
   (4 threads each) and separate repeat checkpoints; only the loopback port
   differs for repeat 3, and the inference config-core hash is equal.
6. Cloud was disabled and no cloud API key was passed to the runner. Invalid
   proposals were rejected by the deterministic validator, never accepted as
   truth or repaired.

## Models

- `qwen2.5:3b-instruct-q4_K_M`
- `qwen3:4b-instruct-2507`
- `qwen2.5:7b-instruct-q4_K_M` — post-selection reference: 12/12 task records (9 successful), utility=0.666667, validity=0.416667, failures=3 {'PROPOSAL_JSON_PARSE_ERROR': 3}, timeouts=0, p50/p95=51294.336/179769.628 ms, tok/s=3.1082

## Repeat detail

- repeat 1: status=COMPLETED, e_records=120, f_records=120, utility=0.89375, utility_ci_95=[0.872917, 0.914583], validity=0.575, failures=0, base_url=http://127.0.0.1:11435, config_core_matches_root=True, checkpoint_ok=True
- repeat 2: status=COMPLETED, e_records=120, f_records=120, utility=0.854167, utility_ci_95=[0.83125, 0.875], validity=0.416667, failures=0, base_url=http://127.0.0.1:11435, config_core_matches_root=True, checkpoint_ok=True
- repeat 3: status=COMPLETED, e_records=120, f_records=120, utility=0.854167, utility_ci_95=[0.83125, 0.875], validity=0.416667, failures=0, base_url=http://127.0.0.1:11436, config_core_matches_root=True, checkpoint_ok=True

## Proposal validity analysis

- Raw proposals received: 360; valid: 169; invalid: 191.
- Invalid reasons: JSON parse failures=0, provider/transport failures=0, schema-contract invalid=157, allocation-sum invalid=34, not-an-object=0.
- Schema-invalid records are all duplicate-array-item rejections: True; duplicate field counts: {'candidate_actions': 51, 'reason_codes': 138, 'scenario_ids': 75}.
- Rejection code counts: {'ALLOCATION_SUM_INVALID': 34, 'PROPOSAL_SCHEMA_INVALID': 157}.
- Invalid handling: all rejected=True, invalid accepted as truth=0, invalid with zero proposal score=191, invalid with numeric score 1=191.
- Raw vs final: raw validity=0.469444, final Arm E utility=0.867361, F deterministic utility=1.0, deterministic components mean=1.0.

## Integrity

- Checkpoints complete and expected task ids present: True
- Root freeze SHA-256: `bb2f6dd05f585bdf11c5625ca3c7e454d39e980ab509f19f53c516d520d187ea`
- Normalized inference config-core SHA-256: `1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7`
- Model digests by repeat match root digest: True
- Model digests by repeat: {1: '357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b', 2: '357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b', 3: '357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b'}
- Config-core hashes by repeat match root: True
- Config-core hashes by repeat: {1: '1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7', 2: '1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7', 3: '1d39a380291f626664e0aa8c6b36d6152ef325c30eb467b0c6a4e8187a43b9d7'}
- Prompt digests by repeat: {1: 'c33857ebd50991d3b5be8709c1be8a0fd5327077527c470f62cd79e1b9b56c74', 2: 'c33857ebd50991d3b5be8709c1be8a0fd5327077527c470f62cd79e1b9b56c74', 3: 'c33857ebd50991d3b5be8709c1be8a0fd5327077527c470f62cd79e1b9b56c74'}; consistent across repeats: True; matches rc.3 root digest: False
- Root freeze prompt digest: `b10224536d2bc92fdf34b96b3ccb541d99058b09679b4922cc9c64c5bcc2c4dd` (ordering-only artifact; see limitations)
- Endpoints by repeat: {1: 'http://127.0.0.1:11435', 2: 'http://127.0.0.1:11435', 3: 'http://127.0.0.1:11436'}
- No external fallback: True; no paid calls: True; all E provider=ollama: True

## Limitations

- CPU-only shared host (no GPU); each local call used 4 request threads on a dedicated loopback Ollama instance. Repeats 2 and 3 ran concurrently on separate dedicated ports; the 7B reference attempt shared the host for part of that period (up to three 4-thread workers, 12 threads total) while other agents ran OCR/retrieval/cloud work.
- Small local models (3B-7B) can emit schema-invalid or low-quality proposals; invalid outputs are scored as failures, never repaired or treated as truth.
- Temperature 0 reduces but does not eliminate model stochasticity; repeats are required to estimate variance.
- Prompts are represented by SHA-256 digests only; raw prompt bodies are not stored.
- Arm E is local-only (no cloud fallback); Arm F deterministic baseline is included for paired utility comparison.
- The rc.3 root freeze stores its 120 prompt specs in corpus order (digest b1022453…), while the actual runner executes the same tasks in stratified order (digest c33857eb…); the task set and every per-task prompt spec are identical, and all three repeats share the actual c33857eb… prompt digest. This is an ordering-only metadata artifact; the root freeze is preserved unchanged and the per-repeat configs/freezes are internally consistent.
- The qwen2.5:7b-instruct-q4_K_M dev row is a post-selection reference pilot: it was run on the same frozen 12 dev tasks after selection and was not used to re-select or change the frozen 3B held-out model.
- Parallel repeats used different loopback Ollama ports. Only base_url differs from the root freeze; model digest, prompt, tasks, rubric, sampling, context, thread/batch, timeout, retries and strict schema are identical (verified by the normalized config-core hash).

## Reproduction

```bash
python scripts/run_arm_e.py --pilot-models qwen2.5:3b-instruct-q4_K_M,qwen3:4b-instruct-2507 --repeats 3
python scripts/run_arm_e.py --resume --repeats 3 --repeat-index 2 --local-base-url http://127.0.0.1:11435
python scripts/run_arm_e.py --resume --repeats 3 --repeat-index 3 --allow-endpoint-variation --local-base-url http://127.0.0.1:11436
python scripts/run_arm_e.py --pilot-models qwen2.5:7b-instruct-q4_K_M --root benchmarks/results/arm-e-7b-dev-20261224-c --local-base-url http://127.0.0.1:11437
python scripts/run_arm_e.py --resume --root benchmarks/results/arm-e-20261224T130500Z --import-reference-pilot-root benchmarks/results/arm-e-7b-dev-20261224-c
python scripts/run_arm_e.py --resume --root benchmarks/results/arm-e-20261224T130500Z --assemble-evidence
```

Prompt bodies are not stored; prompts are represented by SHA-256 digests.
Manifest files: 53.
