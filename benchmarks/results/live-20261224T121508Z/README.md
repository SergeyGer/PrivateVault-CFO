# PrivateVault CFO live privacy–utility benchmark

- Generated: `2026-12-24T13:19:03Z`
- Label: **live** (provider live: True)
- Release: `v1.0.0-rc.2`
- Corpus: `corpus_v1` manifest `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`
- Tasks planned: 120 on P09, P10
- Stop reason: `COMPLETED`
- Actual paid spend: $1.400394 of $5.00 total cap

| Arm | Name | Coverage | Utility | 95% CI | Proposal valid | Invalid proposals | Leakage events | Failures | p50 ms | p95 ms | Cost USD |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| A | Full Context | 1.000 | 0.9917 | 0.9833–0.9979 | 0.9667 | 4 | 2824 | 0 | 1936.2 | 2752.7 | 0.690405 |
| B | PII redaction | 1.000 | 0.9833 | 0.9708–0.9938 | 0.9333 | 8 | 0 | 0 | 1889.8 | 2996.4 | 0.690076 |
| C | Ratio masking | 1.000 | 0.9979 | 0.9938–1.0000 | 0.9917 | 1 | 0 | 0 | 1032.4 | 1814.7 | 0.009340 |
| D | Strict minimization | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 1251.1 | 2176.4 | 0.010573 |
| F | Deterministic No-LLM Baseline | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 1.6 | 13.8 | 0.000000 |

AC-09: **PASS** — Strict D utility >= 90% of full-context A utility
AC-10 (in-scope leakage/local gate): **BLOCKED** — E/F coverage is incomplete
AC-10 existing-definition status: **PARTIAL**

Raw per-task outputs are under `raw/`. Prompts are represented by SHA-256 digests only.
The benchmark uses the frozen synthetic corpus and does not use production runtime or real PII.
