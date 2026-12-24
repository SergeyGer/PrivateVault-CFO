# PrivateVault CFO live privacy–utility benchmark

- Generated: `2026-12-24T13:13:15Z`
- Label: **live** (provider live: True)
- Release: `v1.0.0-rc.2`
- Corpus: `corpus_v1` manifest `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`
- Tasks planned: 120 on P09, P10
- Stop reason: `COMPLETED`
- Actual paid spend: $1.351908 of $5.00 total cap

| Arm | Name | Coverage | Utility | 95% CI | Proposal valid | Invalid proposals | Leakage events | Failures | p50 ms | p95 ms | Cost USD |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| A | Full Context | 1.000 | 0.9896 | 0.9792–0.9958 | 0.9583 | 5 | 3960 | 0 | 2050.1 | 3320.2 | 0.640642 |
| B | PII redaction | 1.000 | 0.9958 | 0.9896–1.0000 | 0.9833 | 2 | 600 | 0 | 1942.2 | 3424.1 | 0.690609 |
| C | Ratio masking | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 240 | 0 | 1725.0 | 2617.1 | 0.010110 |
| D | Strict minimization | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 1805.4 | 2777.3 | 0.010546 |
| F | Deterministic No-LLM Baseline | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 7.5 | 11.8 | 0.000000 |

AC-09: **PASS** — Strict D utility >= 90% of full-context A utility
AC-10 (in-scope leakage/local gate): **BLOCKED** — E/F coverage is incomplete
AC-10 existing-definition status: **PARTIAL**

Raw per-task outputs are under `raw/`. Prompts are represented by SHA-256 digests only.
The benchmark uses the frozen synthetic corpus and does not use production runtime or real PII.
