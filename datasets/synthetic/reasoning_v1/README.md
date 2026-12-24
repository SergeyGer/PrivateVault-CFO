# Synthetic advanced-reasoning benchmark `reasoning_v1` (PV-1206)

**Synthetic-only notice:** every profile, account, transaction, document,
merchant, goal and balance in this dataset is fictional and derived from the
frozen `datasets/synthetic/corpus_v1` corpus. No scraped statements, no real
persons, no real bank accounts and no live credentials are used. The generated
tasks are released under CC0-1.0; the builder and benchmark code are
Apache-2.0.

This is a **separate research benchmark** for v1.0.0-rc.3. It is **not** a
replacement for the frozen privacy–utility acceptance benchmark
(`pvcfo/benchmark/harness.py`, `docs/benchmark.md`, AC-09/AC-10) and it is not
used to alter any release gate or acceptance result.

## Contents

| File | Purpose |
|---|---|
| `specs.json` | Hand-authored task prompts, typed deterministic references, atomic rubric criteria and context selectors. |
| `tasks.jsonl` | Frozen task file: prompt, expected structured answer, resolved rubric, evidence refs, markers, baseline reference, context and provenance. |
| `rubric.json` | Global criterion types, scoring convention and failure categories. |
| `manifest.json` | File hashes, corpus provenance, split/family counts, build metadata. |
| `provenance.json` | Source, generation method, held-out policy and synthetic-only statement. |
| `build.py` | Reproducible builder (seeds temporary profile DBs and uses the local deterministic engine). |

## Splits

The frozen corpus split is profile-disjoint. This benchmark uses:

- **dev:** 20 tasks on `P07` (10) and `P08` (10).
- **heldout:** 20 tasks on `P09` (10) and `P10` (10).

Tasks were authored and the rubric/prompt shape was developed on dev. Held-out
task expected answers were generated programmatically from the frozen corpus
and deterministic engine; no prompt/rubric tuning was performed against
held-out LLM results. The held-out profiles are the same frozen test profiles
used by the acceptance benchmark, but these tasks are separate and are not
advisory/intent tasks from `advisory_tasks.jsonl`.

## Families (40 tasks)

| Family | Count | What it probes |
|---|---:|---|
| `ambiguous_intents` | 5 | Missing objective/window/definition; must clarify rather than guess. |
| `conflicting_constraints` | 5 | Infeasible combinations of goals/reserves/purchases; must expose the shortfall. |
| `incomplete_information` | 5 | Missing lease/return/FX assumptions; must ask or state assumptions. |
| `scenario_explanation` | 6 | Why income/expense/FX/purchase shocks change cash, runway, goals or net worth. |
| `evidence_grounding` | 6 | Cite specific transactions, receipts, statements or transfer pairs. |
| `multi_step_calculation` | 8 | Goal funding, savings rate/runway, net-worth shocks, forecast comparison and reconciliation. |
| `insufficient_evidence` | 5 | Absent vehicle/rate/tax/FX forecast/childcare evidence; must abstain. |

## Expected answers and rubric

Expected answers are the deterministic local-engine answers for each typed
`baseline_reference` (ledger snapshot, forecast baseline, scenario engine,
portfolio exposure, goal helper and corpus evidence lookup). The local LLM
does not receive this typed reference or the expected answer. It receives the
natural-language prompt plus a minimized evidence context. Scoring is
deterministic: atomic criteria check status, answer fields, required citations,
citation precision, assumptions, abstention/no-fabrication and explanation
driver keywords. No LLM judge is used.

`max_score` is the sum of frozen criterion weights per task; the reported task
score is `earned / max_score`. Failure categories and the scoring method are in
`rubric.json` and `pvcfo/benchmark/reasoning.py`.

## Rebuild

```bash
.venv/bin/python datasets/synthetic/reasoning_v1/build.py
```

The builder seeds temporary SQLite profile databases outside `data/`, builds
the snapshots through the same local ledger path used by the benchmark, writes
`tasks.jsonl`, `rubric.json`, `manifest.json` and `provenance.json`, and never
mutates the frozen corpus.
