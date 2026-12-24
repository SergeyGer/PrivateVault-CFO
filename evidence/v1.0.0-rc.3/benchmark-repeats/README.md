# Live benchmark repeats (v1.0.0-rc.3 / PV-1205)

This directory aggregates the canonical rc.2 live run and the two approved
additional full repeats of arms A, B, C, D and F (arm E remains skipped).

- Generated: `2026-12-24T14:27:47+00:00`
- Commit: `86a74f7e24218f10043d794e78651232190a018e`
- Repeat directories:
  - `benchmarks/results/live-20261223T085808Z`  - `benchmarks/results/live-20261224T121508Z`  - `benchmarks/results/live-20261224T124629Z`
- Repeats: 3 (required: 3); complete
  A–D/F repeats: 3 of 3
- AC-09 aggregate status: **PASS**
- Frozen prompt/context drift arms: B
- Leakage note: measured leakage includes repeat #2's broadened ACCOUNT_NUMBER detector; see
  `aggregate.md` and `aggregate.json` for per-repeat counts and PII types.
- F deterministic stability: **True**
- Documented live spend: **$4.152829** of the $5.00 cap; remaining **$0.847171**.
- OpenRouter account usage: **$4.165457**.
- OpenRouter account reconciliation: `cost_reconciliation.json` in this directory.

The raw per-run artifacts are mirrored under `runs/<run_id>/`; the original run
directories under `benchmarks/results/` are unchanged. Prompts are represented
by hashes only. The frozen configuration (model `openai/gpt-4.1-nano`, provider
allowlist `azure`, 120 tasks, temperature 0, seed 42, max output 400, strict
schema, cap $5) is recorded per run and enforced by the runner. Failures,
unselected live-* directories and any repeat with incomplete coverage are
reported in `aggregate.json`/`aggregate.md` rather than hidden. Where an arm's
frozen prompt/context digest drifted, the aggregate reports all repeats and
also splits the arm into prompt variants (for example, repeat #2's arm B is
labelled `B/masked-string-v2`).

`aggregate.json` contains all repeat-level values and the per-arm summary;
`aggregate.md` is the readable table. `manifest.json` and `checksums.sha256`
cover the evidence files. The compact summary is
`../metrics/benchmark_repeats.json`.

Reproduce this aggregation (no paid calls):

```bash
.venv/bin/python scripts/aggregate_live_repeats.py
.venv/bin/python scripts/reconcile_openrouter_usage.py
```
