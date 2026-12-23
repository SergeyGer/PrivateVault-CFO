# PrivateVault CFO live privacy–utility benchmark

- Generated: `2026-12-23T10:13:33Z`
- Label: **live** (provider live: True)
- Release: `v1.0.0-rc.2`
- Corpus: `corpus_v1` manifest `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`
- Tasks planned: 120 on P09, P10
- Stop reason: `INCOMPLETE`
- Actual paid spend: $1.400420 of $5.00 total cap

| Arm | Name | Coverage | Utility | 95% CI | Proposal valid | Invalid proposals | Leakage events | Failures | p50 ms | p95 ms | Cost USD |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| A | Full Context | 1.000 | 0.9896 | 0.9792–0.9979 | 0.9583 | 5 | 2820 | 0 | 1964.9 | 3923.3 | 0.690418 |
| B | PII redaction | 1.000 | 0.9854 | 0.9750–0.9938 | 0.9417 | 7 | 0 | 0 | 1748.3 | 2887.8 | 0.690097 |
| C | Ratio masking | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 1003.7 | 1794.9 | 0.009359 |
| D | Strict minimization | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 979.8 | 1949.3 | 0.010547 |
| E | Real Local LLM | 0.000 | 0.0000 | n/a | 0.0000 | 0 | 0 | 0 | 0.0 | 0.0 | 0.000000 |
| F | Deterministic No-LLM Baseline | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 1.3 | 4.8 | 0.000000 |

AC-09: **PASS** — Strict D utility >= 90% of full-context A utility
AC-10 (in-scope leakage/local gate): **BLOCKED** — E/F coverage is incomplete
AC-10 existing-definition status: **PARTIAL**

Raw per-task outputs are under `raw/`. Prompts are represented by SHA-256 digests only.
The benchmark uses the frozen synthetic corpus and does not use production runtime or real PII.
