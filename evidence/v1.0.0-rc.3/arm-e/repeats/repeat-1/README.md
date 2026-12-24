# PrivateVault CFO live privacy–utility benchmark

- Generated: `2026-12-24T15:57:00Z`
- Label: **live** (provider live: False)
- Release: `v1.0.0-rc.3`
- Corpus: `corpus_v1` manifest `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`
- Tasks planned: 120 on P09, P10
- Stop reason: `COMPLETED`
- Actual paid spend: $0.000000 of $5.00 total cap

| Arm | Name | Coverage | Utility | 95% CI | Proposal valid | Invalid proposals | Leakage events | Failures | p50 ms | p95 ms | Cost USD |
|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| E | Real Local LLM | 1.000 | 0.8938 | 0.8729–0.9146 | 0.5750 | 51 | 0 | 0 | 55635.3 | 106185.0 | 0.000000 |
| F | Deterministic No-LLM Baseline | 1.000 | 1.0000 | 1.0000–1.0000 | 1.0000 | 0 | 0 | 0 | 1.3 | 2.0 | 0.000000 |

AC-09: **BLOCKED** — Incomplete A/D coverage or non-positive full-context utility
AC-10 (in-scope leakage/local gate): **PASS** — B-F outbound leakage is zero and E/F are local-only
AC-10 existing-definition status: **PARTIAL**

Raw per-task outputs are under `raw/`. Prompts are represented by SHA-256 digests only.
The benchmark uses the frozen synthetic corpus and does not use production runtime or real PII.
