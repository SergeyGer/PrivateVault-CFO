# PrivateVault CFO — Arm E (local-only LLM) — v1.0.0-rc.3

- Generated: `2026-12-24T15:59:24Z`
- Model selected on dev: `qwen2.5:3b-instruct-q4_K_M`
- Model run on held-out: `qwen2.5:3b-instruct-q4_K_M` (digest `357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b`)
- Dev pilot tasks: 12 (P07/P08 split, no P09/P10 tuning)
- Held-out tasks: 120/120 unique tasks with a completed run
- Repeats completed: 1/3
- Coverage (completed task×repeat cells): 0.333333
- Utility mean / 95% CI: 0.89375 / [0.872917, 0.914583]
- Proposal validity: 0.575
- Leakage events (outbound E/F): 0
- Tokens prompt/generated: 155038 / 15104
- Prompt-eval mean ms: 5183.855
- Generation tok/s (mean/pooled): 2.4664 / 2.2405
- E2E latency p50/p95 ms: 55639.397 / 106189.833
- CPU avg / Ollama RSS peak MB: 62.07 / 2170.96
- Failures: 0
- Local-only: True; external fallback used: False
- Commit: `86a74f7e24218f10043d794e78651232190a018e` (worktree dirty: True)

## Method

1. Built a frozen 12-task DEV pilot from the corpus dev split (P07/P08), one
   task per (profile, intent); held-out P09/P10 was not loaded for selection.
2. Evaluated quantized 3B/4B local models with the same frozen rubric, strict
   JSON schema, temperature 0, seed 42 and local-only runner. Models that did
   not complete the 12-task dev pilot are reported as gaps, not as results.
3. Selected the model on dev utility (tie-breaks: proposal validity, p50 e2e,
   pooled generation tok/s, model name) and froze the config.
4. Ran the full 120-task held-out test split with the selected model and
   Arm F deterministic baseline; each task was appended to JSONL immediately.
5. Repeated the full run; resumes reuse the frozen config and skip completed
   task ids. Cloud was disabled and no cloud API key was passed to the runner.

## Models

- `qwen2.5:3b-instruct-q4_K_M`
- `qwen3:4b-instruct-2507`
- `qwen2.5:7b-instruct-q4_K_M` did not complete a 12-task dev row in this attempt (in-flight run killed under host CPU contention; rc.2 probe timeout).

## Repeat detail

- repeat 1: status=COMPLETED, e_records=120, f_records=120, utility=0.89375, failures=0
- repeat 2: status=PARTIAL, e_records=0, f_records=38, utility=0.0, failures=0
- repeat 3: status=NOT_STARTED, e_records=None, f_records=None, utility=None, failures=None

## Limitations

- CPU-only shared host (no GPU); throughput measured with 4 request threads on a dedicated Ollama instance while other agents ran OCR/retrieval/cloud repeats.
- Small local models (3B-4B) can emit schema-invalid or low-quality proposals; invalid outputs are scored as failures, never repaired or treated as truth.
- Temperature 0 reduces but does not eliminate model stochasticity; repeats are required to estimate variance.
- Prompts are represented by SHA-256 digests only; raw prompt bodies are not stored.
- Arm E is local-only (no cloud fallback); Arm F deterministic baseline is included for paired utility comparison.
- The qwen2.5:7b-instruct-q4_K_M dev-pilot baseline did not produce a 12-task row in this rc.3 attempt: its in-flight dev run was killed under host CPU contention before a task record, consistent with the rc.2 90s availability probe timeout. It was not selected or used on held-out; only the completed 3B/4B dev rows are claimed.
- Only 1 of 3 full 120-task repeats have complete records; coverage is not 1.0.

## Reproduction

```bash
python scripts/run_arm_e.py --pilot-models qwen2.5:3b-instruct-q4_K_M,qwen3:4b-instruct-2507,qwen2.5:7b-instruct-q4_K_M --repeats 3
python scripts/run_arm_e.py --resume --repeats 3
python scripts/run_arm_e.py --assemble-evidence
```

Prompt bodies are not stored; prompts are represented by SHA-256 digests.
Manifest files: 33.
