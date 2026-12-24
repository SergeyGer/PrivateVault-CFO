# PrivateVault CFO benchmark run

- Generated: `2026-12-24T12:25:51Z`
- Label: **mock/replay** (live cloud: BLOCKED)
- Corpus: `corpus_v1` manifest sha256 `b1f11809d16803e552412172046dd547d2d419cedf798148c74c92999cca61f2`
- Tasks: 120 frozen test tasks on P09, P10

| Arm | Name | Utility | Numeric | Proposal | Evidence | Leakage events | Canary leak rate | Failures | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A | Full context | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 2820 | 1.0000 | 0 | 5.37 | 15.98 |
| B | PII redaction | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 5.76 | 18.57 |
| C | Ratio masking | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 5.66 | 12.95 |
| D | Strict minimization | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 75.66 | 338.09 |
| E | Local only | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 5.18 | 14.07 |
| F | Deterministic baseline | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0 | 0.0000 | 0 | 5.12 | 12.51 |

## Provider status

All cloud arms use the deterministic mock/replay provider. This creates a utility ceiling effect: proposal validity/utility is not evidence of live model quality. Real AC-09 evidence remains BLOCKED until a live synthetic run is performed.

## Metrics

- Retrieval transaction recall@10: None
- Retrieval document status: NOT_RUN
- Forecast baseline MAE: 70984
- Forecast ETS: RAN
- ST-11 mean reconstruction error (pp): 4.5557

Raw per-task outputs are under `raw/`. No real data was used.
