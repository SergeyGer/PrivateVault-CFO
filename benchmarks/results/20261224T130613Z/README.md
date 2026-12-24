# PrivateVault CFO benchmark run

- Generated: `2026-12-24T13:06:13Z`
- Label: **mock/replay** (live cloud: BLOCKED)
- Corpus: `corpus_v1` manifest sha256 `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`
- Tasks: 120 frozen test tasks on P09, P10

| Arm | Name | Utility | Numeric | Proposal | Evidence | Leakage events | Canary leak rate | Failures | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | Full context | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 3360 | 1.0000 | 0 | 4.97 | 11.01 |
| B | PII redaction | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 5.30 | 10.82 |
| C | Ratio masking | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 5.16 | 10.79 |
| D | Strict minimization | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 69.71 | 149.96 |
| E | Local only | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 4.72 | 10.02 |
| F | Deterministic baseline | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 4.65 | 9.92 |

## Provider status

All cloud arms use the deterministic mock/replay provider. This creates a utility ceiling effect: proposal validity/utility is not evidence of live model quality. Real AC-09 evidence remains BLOCKED until a live synthetic run is performed.

## Metrics

- Retrieval transaction recall@10: None
- Retrieval document status: NOT_RUN
- Forecast baseline MAE: 70984
- Forecast ETS: RAN
- ST-11 mean reconstruction error (pp): 4.5557

Raw per-task outputs are under `raw/`. No real data was used.
